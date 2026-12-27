"""Add payment mode, refund evidence and a dairy-scoped dealer ledger.

Existing deductions, stock purchases, bills and queued requests are not rewritten.
"""
from alembic import op
import sqlalchemy as sa

revision = 'a51300000001'
down_revision = 'a51200000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('feed_dealers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('name_key', sa.String(640), nullable=False),
        sa.Column('opening_balance', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('opening_date', sa.Date()),
        sa.UniqueConstraint('dairy_id', 'name_key', name='uq_feed_dealer_name'))
    op.create_index('ix_feed_dealers_dairy_id', 'feed_dealers', ['dairy_id'])
    with op.batch_alter_table('stock_purchases') as b:
        b.add_column(sa.Column('dealer_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_stock_purchases_dealer', 'feed_dealers', ['dealer_id'], ['id'])
        b.add_column(sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column('voided_by', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_stock_purchases_voided_by', 'users', ['voided_by'], ['id'])
        b.add_column(sa.Column('void_reason', sa.String(200), nullable=True))
    op.create_table('feed_dealer_payments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('dealer_id', sa.Integer(), sa.ForeignKey('feed_dealers.id'), nullable=False),
        sa.Column('purchase_id', sa.Integer(), sa.ForeignKey('stock_purchases.id')),
        sa.Column('paid_on', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('method', sa.String(8), nullable=False),
        sa.Column('request_key', sa.String(100), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.UniqueConstraint('dairy_id', 'request_key', name='uq_feed_dealer_payment_request'),
        sa.CheckConstraint('amount > 0', name='ck_feed_dealer_payment_positive'))
    op.create_index('ix_feed_dealer_payments_dairy_id', 'feed_dealer_payments', ['dairy_id'])
    op.create_index('ix_feed_dealer_payments_dealer_id', 'feed_dealer_payments', ['dealer_id'])
    op.add_column('feed_sales', sa.Column('payment_mode', sa.String(8), nullable=False, server_default='BILL'))
    op.add_column('feed_sales', sa.Column('refunded_on', sa.Date()))
    op.add_column('feed_sales', sa.Column('refund_method', sa.String(8)))


def downgrade():
    # Refuse destructive downgrade after real financial activity.
    bind = op.get_bind()
    if any(bind.execute(sa.text(q)).scalar() for q in (
        "SELECT count(*) FROM feed_dealers", "SELECT count(*) FROM feed_dealer_payments",
        "SELECT count(*) FROM feed_sales WHERE payment_mode <> 'BILL'",
        "SELECT count(*) FROM stock_purchases WHERE dealer_id IS NOT NULL OR voided_at IS NOT NULL")):
        raise RuntimeError("Cannot downgrade recorded dealer/payment data")
    op.drop_table('feed_dealer_payments')
    with op.batch_alter_table('stock_purchases') as b:
        b.drop_constraint('fk_stock_purchases_dealer', type_='foreignkey')
        b.drop_constraint('fk_stock_purchases_voided_by', type_='foreignkey')
        for c in ('dealer_id', 'voided_by', 'voided_at', 'void_reason'):
            b.drop_column(c)
    op.drop_table('feed_dealers')
    with op.batch_alter_table('feed_sales') as b:
        for c in ('payment_mode', 'refunded_on', 'refund_method'):
            b.drop_column(c)
