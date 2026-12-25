"""Add direct advance receipts without modifying existing billing data."""
from alembic import op
import sqlalchemy as sa

revision = 'a50000000001'
down_revision = 'a49500000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_feed_sales_dairy_sale_date', 'feed_sales', ['dairy_id', 'sale_date'])
    op.create_table('advance_cash_repayments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('paid_on', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('allocations', sa.JSON(), nullable=False),
        sa.Column('request_id', sa.String(64), nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('dairy_id', 'request_id', name='uq_cash_advance_request'),
        sa.CheckConstraint('amount > 0', name='ck_cash_advance_amount'))
    op.create_index('ix_cash_advance_dairy_date', 'advance_cash_repayments', ['dairy_id', 'paid_on'])
    op.create_index('ix_cash_advance_farmer_date', 'advance_cash_repayments', ['dairy_id', 'customer_id', 'paid_on'])


def downgrade():
    # Refuse to discard financial receipts.
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM advance_cash_repayments')).scalar():
        raise RuntimeError('Cannot downgrade: direct advance repayments exist')
    op.drop_table('advance_cash_repayments')
    op.drop_index('ix_feed_sales_dairy_sale_date', table_name='feed_sales')
