from alembic import op
import sqlalchemy as sa
revision = 'a41500000001'
down_revision = 'a40700000001'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('settlement_credit_drafts',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('customer_id',sa.Integer(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('start_date',sa.Date(),nullable=False),sa.Column('end_date',sa.Date(),nullable=False),
        sa.Column('kind',sa.String(12),nullable=False),sa.Column('value',sa.Numeric(14,4),nullable=False),
        sa.Column('created_by',sa.Integer(),sa.ForeignKey('users.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','customer_id','start_date','end_date','kind',name='uq_settlement_credit_draft'))

def downgrade():
    op.drop_table('settlement_credit_drafts')
