"""Gross-rate Diwali withholding and auditable award liability, without backfill."""
from alembic import op
import sqlalchemy as sa

revision = 'a48400000001'
down_revision = 'a48300000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('scan_rows', sa.Column('bakshis_withheld', sa.Numeric(14, 2), nullable=True))
    op.add_column('scan_rows', sa.Column('settled_bill_id', sa.Integer(), sa.ForeignKey('customer_bills.id', name='fk_scan_settled_bill'), nullable=True))
    op.add_column('v3_milk_collections', sa.Column('settled_bill_id', sa.Integer(), sa.ForeignKey('customer_bills.id', name='fk_v3_settled_bill'), nullable=True))
    op.add_column('milk_bonus_awards', sa.Column('deferred_amount_snapshot', sa.Numeric(14, 2), nullable=True))


def downgrade():
    raise RuntimeError('Keep frozen settlement metadata; roll back code only.')
