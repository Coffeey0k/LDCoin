"""Store one editable bot response per chat and Telegram user."""
from alembic import op
import sqlalchemy as sa

revision = "0010_persistent_bot_messages"
down_revision = "0009_merge_pet_income_heads"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "bot_messages",
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("chat_id", "user_id"),
    )


def downgrade():
    op.drop_table("bot_messages")
