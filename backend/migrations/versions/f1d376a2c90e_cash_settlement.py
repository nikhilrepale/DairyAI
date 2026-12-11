"""Farmer cash payout preferences and audited cash term disbursements.

Revision ID: f1d376a2c90e
Revises: a38d12e5c750
"""
from alembic import op
import sqlalchemy as sa

revision = 'f1d376a2c90e'
down_revision = 'a38d12e5c750'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('customers') as batch:
        batch.add_column(sa.Column('payout_method', sa.String(8), nullable=False,
                                   server_default='BANK'))
        batch.create_check_constraint('ck_customer_payout_method',
                                      "payout_method IN ('BANK','CASH')")
    op.create_table('cash_bill_payments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('period_id', sa.Integer(), sa.ForeignKey('billing_periods.id'), nullable=False),
        sa.Column('bill_id', sa.Integer(), sa.ForeignKey('customer_bills.id'), nullable=False, unique=True),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('paid_on', sa.Date(), nullable=False),
        sa.Column('note', sa.String(255), nullable=False, server_default=''),
        sa.Column('recorded_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('amount > 0', name='ck_cash_bill_positive'))
    for col in ('dairy_id', 'period_id', 'customer_id'):
        op.create_index(f'ix_cash_bill_payments_{col}', 'cash_bill_payments', [col])


def downgrade():
    op.drop_table('cash_bill_payments')
    with op.batch_alter_table('customers') as batch:
        batch.drop_constraint('ck_customer_payout_method', type_='check')
        batch.drop_column('payout_method')
