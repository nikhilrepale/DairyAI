"""Current-term owner overrides and auditable distribution source windows."""
from alembic import op
import sqlalchemy as sa

revision = "a49500000001"
down_revision = "a49100000001"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("farmer_term_kapat",
        sa.Column("dairy_id", sa.Integer(), sa.ForeignKey("dairies.id"), primary_key=True),
        sa.Column("farmer_id", sa.Integer(), sa.ForeignKey("customers.id"), primary_key=True),
        sa.Column("effective_from", sa.Date(), primary_key=True),
        sa.Column("annual_interest_rate", sa.Numeric(8,4)),
        sa.Column("use_dairy_interest", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("installment_total", sa.Numeric(12,2)))
    op.add_column("settlement_credit_drafts", sa.Column("source_start", sa.Date()))
    op.add_column("settlement_credit_drafts", sa.Column("source_end", sa.Date()))

def downgrade():
    op.drop_column("settlement_credit_drafts", "source_end")
    op.drop_column("settlement_credit_drafts", "source_start")
    op.drop_table("farmer_term_kapat")
