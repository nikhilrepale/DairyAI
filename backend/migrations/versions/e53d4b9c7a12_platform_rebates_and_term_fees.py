"""Platform fees, term-based advance interest, farmer differences, annual rebates.

Revision ID: e53d4b9c7a12
Revises: a87c6d13e492
"""
from alembic import op
import sqlalchemy as sa

revision = 'e53d4b9c7a12'
down_revision = 'a87c6d13e492'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('advances') as batch:
        batch.add_column(sa.Column('term_interest_rate', sa.Numeric(8, 4), nullable=True))
    op.create_table('platform_administrators',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('user_id',sa.Integer,sa.ForeignKey('users.id'),nullable=False,unique=True),
        sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()))
    op.create_table('platform_configuration',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('bank_details_encrypted',sa.Text),sa.Column('updated_by',sa.Integer,sa.ForeignKey('users.id')))
    op.create_table('platform_dairy_pricing',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('effective_from',sa.Date,nullable=False),sa.Column('farmer_term_fee',sa.Numeric(12,2),nullable=False,server_default='0'),
        sa.Column('owner_term_fee',sa.Numeric(12,2),nullable=False,server_default='0'),
        sa.Column('accepted_at',sa.DateTime(timezone=True)),
        sa.Column('accepted_by',sa.Integer,sa.ForeignKey('users.id')),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now()),
        sa.UniqueConstraint('dairy_id','effective_from',name='uq_platform_dairy_fee_date'),
        sa.CheckConstraint('farmer_term_fee >= 0 AND owner_term_fee >= 0',name='ck_platform_dairy_fees'))
    op.create_table('platform_farmer_fees',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('customer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.Column('effective_from',sa.Date,nullable=False),sa.Column('fee',sa.Numeric(12,2),nullable=False),
        sa.Column('accepted_at',sa.DateTime(timezone=True)),
        sa.Column('accepted_by',sa.Integer,sa.ForeignKey('users.id')),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_platform_farmer_fee_date'),
        sa.CheckConstraint('fee >= 0',name='ck_platform_farmer_fee'))
    op.create_table('farmer_milk_differences',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('customer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.Column('effective_from',sa.Date,nullable=False),sa.Column('per_litre',sa.Numeric(10,4),nullable=False),
        sa.Column('note',sa.String(255),nullable=False,server_default=''),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_farmer_difference_date'))
    op.create_table('annual_milk_rebates',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('customer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.Column('year',sa.Integer,nullable=False),sa.Column('per_litre',sa.Numeric(10,4),nullable=False),
        sa.Column('payout_start',sa.Date,nullable=False),sa.Column('payout_end',sa.Date,nullable=False),
        sa.Column('litres_snapshot',sa.Numeric(14,3)),sa.Column('amount_snapshot',sa.Numeric(14,2)),
        sa.Column('status',sa.String(12),nullable=False,server_default='DRAFT'),
        sa.Column('approved_by',sa.Integer,sa.ForeignKey('users.id')),
        sa.Column('approved_at',sa.DateTime(timezone=True)),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','customer_id','year',name='uq_annual_rebate_once'),
        sa.CheckConstraint('per_litre >= 0',name='ck_annual_rebate_rate'))
    op.create_table('platform_fee_allocations',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('bill_id',sa.Integer,sa.ForeignKey('customer_bills.id'),nullable=False,unique=True),
        sa.Column('period_id',sa.Integer,sa.ForeignKey('billing_periods.id'),nullable=False,index=True),
        sa.Column('amount',sa.Numeric(12,2),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now()),
        sa.CheckConstraint('amount > 0',name='ck_platform_fee_allocation_positive'))
    op.create_table('platform_subscription_invoices',sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('period_id',sa.Integer,sa.ForeignKey('billing_periods.id'),nullable=False,unique=True),
        sa.Column('amount',sa.Numeric(12,2),nullable=False),
        sa.Column('status',sa.String(16),nullable=False,server_default='DUE'),
        sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now()),
        sa.CheckConstraint('amount > 0',name='ck_platform_invoice_positive'))


def downgrade():
    # Never silently destroy financial ledgers in a downgrade.
    raise RuntimeError('Finance migration requires a supervised rollback and reconciled backups')
