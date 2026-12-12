"""Merge the two pet-income migration heads.

Both 0008 migrations are required:
- pet_hourly_income adds collection timestamps.
- pet_income_balance updates the hourly rates of existing pets.
"""
revision = "0009_merge_pet_income_heads"
down_revision = ("0008_pet_hourly_income", "0008_pet_income_balance")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
