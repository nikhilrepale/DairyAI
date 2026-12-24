"""Admin-controlled, effective-dated basic deductions and new dairy activation."""
from alembic import op
import sqlalchemy as sa

revision = "a49000000001"
down_revision = "a48900000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dairy_rule_access", sa.Column("onboarding", sa.JSON(), nullable=True))
    op.create_table("dairy_kapat_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dairy_id", sa.Integer(), sa.ForeignKey("dairies.id"), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approval_note", sa.String(500), nullable=False))
    op.create_index("ix_dairy_kapat_date", "dairy_kapat_versions", ["dairy_id", "effective_from", "id"])


def downgrade():
    op.drop_index("ix_dairy_kapat_date", table_name="dairy_kapat_versions")
    op.drop_table("dairy_kapat_versions")
    op.drop_column("dairy_rule_access", "onboarding")
