"""Add hourly pet income and collection timestamps."""
from alembic import op
import sqlalchemy as sa

revision = "0008_pet_hourly_income"
down_revision = "0007_catalog_service_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "user_pets",
        sa.Column("last_collected_at", sa.DateTime(timezone=True), nullable=True),
    )
    bind = op.get_bind()
    bind.execute(sa.text("""
        UPDATE user_pets
        SET income_per_hour = CASE rarity
            WHEN 'ordinary' THEN 5
            WHEN 'uncommon' THEN 10
            WHEN 'rare' THEN 20
            WHEN 'epic' THEN 35
            WHEN 'legendary' THEN 60
            ELSE 5
        END
        WHERE income_per_hour IS NULL OR income_per_hour <= 0
    """))
    # Start existing active pets at migration time; never grant retroactive income.
    bind.execute(sa.text("""
        UPDATE user_pets
        SET last_collected_at = CURRENT_TIMESTAMP
        WHERE active = TRUE AND last_collected_at IS NULL
    """))


def downgrade():
    op.drop_column("user_pets", "last_collected_at")
