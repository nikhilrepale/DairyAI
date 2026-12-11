"""Track new subscription accruals and verified remittances."""
from alembic import op
import sqlalchemy as sa
revision = 'a40700000001'
down_revision = 'e3120f8b401a'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('platform_dairy_pricing', sa.Column('collection_cycle', sa.String(10), nullable=False, server_default='LEGACY'))
    op.create_table('platform_remittances',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('dairy_id', sa.Integer, sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('period_id', sa.Integer, sa.ForeignKey('billing_periods.id'), nullable=False, unique=True),
        sa.Column('cycle_end', sa.Date, nullable=False),
        sa.Column('farmer_amount', sa.Numeric(12,2), nullable=False),
        sa.Column('owner_amount', sa.Numeric(12,2), nullable=False),
        sa.Column('export_id', sa.Integer, sa.ForeignKey('bank_payment_exports.id')),
        sa.Column('paid_at', sa.DateTime(timezone=True)),
        sa.Column('payment_reference', sa.String(120)),
        sa.CheckConstraint('farmer_amount >= 0 AND owner_amount >= 0', name='ck_remittance_amounts'))
    op.create_index('ix_platform_remittances_dairy_id','platform_remittances',['dairy_id'])
    op.create_index('ix_platform_remittances_export_id','platform_remittances',['export_id'])

def downgrade():
    # Financial records must be retained; do not silently drop a live ledger.
    if op.get_bind().execute(sa.text('SELECT count(*) FROM platform_remittances')).scalar():
        raise RuntimeError('Reconcile and archive remittances before downgrade')
    op.drop_table('platform_remittances')
    op.drop_column('platform_dairy_pricing','collection_cycle')
