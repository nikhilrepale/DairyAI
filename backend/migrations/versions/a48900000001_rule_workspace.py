"""Store dairy-selected basic rules and farmer-directory columns."""
from alembic import op
import sqlalchemy as sa

revision = "a48900000001"
down_revision = "a48800000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dairy_rule_access", sa.Column("ui_settings", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("dairy_rule_access", "ui_settings")
