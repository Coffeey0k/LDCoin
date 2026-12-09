"""Repair the user identity columns used by the current ORM without data loss.

This is intentionally additive for databases that were previously stamped at an
older Alembic revision while their legacy `users` table was only partly migrated.
"""
import sqlalchemy as sa
from alembic import op
from app.db import Base
from app import models  # noqa: F401

revision = "0005_repair_users_identity"
down_revision = "0004_reconcile_user_preferences"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" not in inspector.get_table_names():
        Base.metadata.create_all(bind=bind)
        inspector = sa.inspect(bind)

    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("users")}

    # The internal UUID is the stable key referenced by all current tables.
    if "id" not in columns:
        op.add_column("users", sa.Column("id", sa.String(length=36), nullable=True))
    bind.execute(sa.text("UPDATE users SET id = gen_random_uuid()::text WHERE id IS NULL"))
    id_info = {column["name"]: column for column in sa.inspect(bind).get_columns("users")}["id"]
    if id_info.get("nullable", True):
        op.alter_column("users", "id", existing_type=id_info["type"], nullable=False)

    # Telegram ID may be absent in an old schema. Keep it nullable for legacy
    # rows that cannot safely be mapped to a Telegram account.
    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "telegram_id" not in columns:
        op.add_column("users", sa.Column("telegram_id", sa.BigInteger(), nullable=True))
        columns.add("telegram_id")

    for alias in ("tg_id", "telegram_user_id", "telegramid"):
        if alias in columns:
            quoted = '"' + alias.replace('"', '""') + '"'
            bind.execute(sa.text(
                f"UPDATE users SET telegram_id = NULLIF({quoted}::text, '')::bigint "
                f"WHERE telegram_id IS NULL AND {quoted} IS NOT NULL "
                f"AND {quoted}::text ~ '^[0-9]+$'"
            ))

    # Preserve duplicate legacy records but avoid duplicate Telegram identities.
    bind.execute(sa.text("""
        WITH duplicates AS (
            SELECT ctid, ROW_NUMBER() OVER (PARTITION BY telegram_id ORDER BY ctid) AS rn
            FROM users WHERE telegram_id IS NOT NULL
        )
        UPDATE users AS u SET telegram_id = NULL
        FROM duplicates AS d WHERE u.ctid = d.ctid AND d.rn > 1
    """))

    inspector = sa.inspect(bind)
    unique_sets = [
        set(item.get("column_names") or [])
        for item in inspector.get_unique_constraints("users")
    ]
    primary_columns = set((inspector.get_pk_constraint("users") or {}).get("constrained_columns") or [])
    unique_indexes = [
        set(item.get("column_names") or [])
        for item in inspector.get_indexes("users") if item.get("unique")
    ]
    if {"id"} not in unique_sets and {"id"} not in unique_indexes and primary_columns != {"id"}:
        op.create_index("uq_users_id_repaired", "users", ["id"], unique=True)

    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("users")}
    if "ix_users_telegram_id" not in indexes:
        op.create_index(
            "ix_users_telegram_id", "users", ["telegram_id"], unique=True,
            postgresql_where=sa.text("telegram_id IS NOT NULL"),
        )

    # A previous bot version may have left this required legacy PK column in
    # place. Supply a default for new inserts; existing values are untouched.
    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("users")}
    legacy = columns.get("user_id")
    if legacy is not None and legacy.get("default") is None:
        kind = legacy["type"]
        if isinstance(kind, sa.Integer):
            sequence = "users_user_id_legacy_seq"
            op.execute(sa.text(f"CREATE SEQUENCE IF NOT EXISTS {sequence}"))
            op.execute(sa.text(
                f"SELECT setval('{sequence}', COALESCE((SELECT MAX(user_id) FROM users), 0) + 1, false)"
            ))
            op.execute(sa.text(
                f"ALTER TABLE users ALTER COLUMN user_id SET DEFAULT nextval('{sequence}')"
            ))
            op.execute(sa.text(f"ALTER SEQUENCE {sequence} OWNED BY users.user_id"))
        elif isinstance(kind, (sa.String, sa.Text)):
            op.alter_column("users", "user_id", existing_type=kind,
                            server_default=sa.text("gen_random_uuid()::text"))
        elif isinstance(kind, sa.Uuid):
            op.alter_column("users", "user_id", existing_type=kind,
                            server_default=sa.text("gen_random_uuid()"))

    # Create any current tables that were skipped by an interrupted old rollout.
    Base.metadata.create_all(bind=bind)


def downgrade():
    # Repair migration is deliberately non-destructive.
    pass
