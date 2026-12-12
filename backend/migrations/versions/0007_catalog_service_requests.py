"""Restore legacy service catalog and owner-reviewed requests."""
from alembic import op
import uuid
import sqlalchemy as sa

revision = "0007_catalog_service_requests"
down_revision = "0006_default_lavender_theme"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "catalog_requests",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_key", sa.String(length=64), nullable=False),
        sa.Column("item_name", sa.String(length=100), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_catalog_requests_user_id", "catalog_requests", ["user_id"])
    op.create_index("ix_catalog_requests_item_key", "catalog_requests", ["item_key"])
    op.create_index("ix_catalog_requests_status", "catalog_requests", ["status"])

    shop = sa.table(
        "shop_items",
        sa.column("id", sa.String(length=36)),
        sa.column("item_key", sa.String),
        sa.column("name", sa.String),
        sa.column("category", sa.String),
        sa.column("price", sa.BigInteger),
        sa.column("active", sa.Boolean),
    )
    bind = op.get_bind()
    products = [
        ("anti_warn", "🛡️ Антиварн", "service", 5000, True),
        ("immunity", "🛡️ Иммунитет на чистке", "service", 10000, True),
        ("unban", "🔓 Запрос на разбан", "service_request", 200000, True),
        ("admin", "👑 Запрос на админку", "service_request", 50000, True),
    ]
    for item_key, name, category, price, active in products:
        exists = bind.execute(
            sa.text("SELECT 1 FROM shop_items WHERE item_key = :key"),
            {"key": item_key},
        ).first()
        if not exists:
            bind.execute(shop.insert().values(
                id=str(uuid.uuid4()),
                item_key=item_key, name=name, category=category, price=price, active=active
            ))


def downgrade():
    op.drop_index("ix_catalog_requests_status", table_name="catalog_requests")
    op.drop_index("ix_catalog_requests_item_key", table_name="catalog_requests")
    op.drop_index("ix_catalog_requests_user_id", table_name="catalog_requests")
    op.drop_table("catalog_requests")
    # Keep catalog rows on downgrade to avoid deleting users' service catalog configuration.
