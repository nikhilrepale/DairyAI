"""Effective dated farmer-specific litre ghasara."""
from alembic import op
import sqlalchemy as sa

revision = 'a44700000001'
down_revision = 'a42900000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('farmer_litre_ghasara',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('base_litres', sa.Numeric(10, 3), nullable=False),
        sa.Column('deduction_litres', sa.Numeric(10, 3), nullable=False),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.UniqueConstraint('dairy_id','customer_id','effective_from',name='uq_farmer_ghasara_date'),
        sa.CheckConstraint('base_litres > 0 AND deduction_litres >= 0 AND deduction_litres < base_litres',
                           name='ck_farmer_ghasara_ratio'))


def downgrade():
    op.drop_table('farmer_litre_ghasara')
