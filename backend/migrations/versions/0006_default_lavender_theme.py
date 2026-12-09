"""Use the selected lavender theme as the default for new accounts."""
import sqlalchemy as sa
from alembic import op

revision = "0006_default_lavender_theme"
down_revision = "0005_repair_users_identity"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "user_settings" not in sa.inspect(bind).get_table_names():
        return
    columns = {column["name"]: column for column in sa.inspect(bind).get_columns("user_settings")}
    theme = columns.get("theme")
    if theme is not None:
        # The previous UI had no working theme selector; old "light" values
        # were the schema default. Preserve any explicitly different theme.
        bind.execute(sa.text("UPDATE user_settings SET theme = 'lavender' WHERE theme IS NULL OR theme = 'light'"))
        op.alter_column(
            "user_settings", "theme",
            existing_type=theme["type"],
            server_default=sa.text("'lavender'"),
        )


def downgrade():
    # Existing theme selections are preserved; do not revert account settings.
    pass
