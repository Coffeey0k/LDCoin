"""Increase passive income for all pet rarities."""
from alembic import op
import sqlalchemy as sa

revision = "0008_pet_income_balance"
down_revision = "0007_catalog_service_requests"
branch_labels = None
depends_on = None


def upgrade():
    # Update existing pets as well as the defaults used for newly hatched pets.
    op.execute(sa.text("""
        UPDATE user_pets
        SET income_per_hour = CASE rarity
            WHEN 'ordinary' THEN 150
            WHEN 'uncommon' THEN 300
            WHEN 'rare' THEN 600
            WHEN 'epic' THEN 1200
            WHEN 'legendary' THEN 2400
            ELSE income_per_hour
        END
    """))


def downgrade():
    op.execute(sa.text("""
        UPDATE user_pets
        SET income_per_hour = CASE rarity
            WHEN 'ordinary' THEN 5
            WHEN 'uncommon' THEN 10
            WHEN 'rare' THEN 20
            WHEN 'epic' THEN 35
            WHEN 'legendary' THEN 60
            ELSE income_per_hour
        END
    """))
