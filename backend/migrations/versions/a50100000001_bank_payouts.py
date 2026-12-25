"""Add segregated bank payout records without rewriting invoices or ledgers."""
from alembic import op
import sqlalchemy as sa
revision = 'a50100000001'
down_revision = 'a50000000001'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('bank_payout_profiles',
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), primary_key=True),
        sa.Column('bank', sa.String(12), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('template', sa.JSON(), nullable=False),
        sa.Column('validation_note', sa.String(255), nullable=False),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table('bank_payout_batches',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('source_kind', sa.String(12), nullable=False),
        sa.Column('source_id', sa.Integer(), nullable=False),
        sa.Column('bank', sa.String(12), nullable=False),
        sa.Column('payment_date', sa.Date(), nullable=False),
        sa.Column('template', sa.JSON(), nullable=False),
        sa.Column('filename', sa.String(160), nullable=False),
        sa.Column('file_sha256', sa.String(64), nullable=False),
        sa.Column('file_encrypted', sa.Text(), nullable=False),
        sa.Column('export_id', sa.Integer(), sa.ForeignKey('bank_payment_exports.id')),
        sa.Column('parent_id', sa.Integer(), sa.ForeignKey('bank_payout_batches.id')),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('downloaded_at', sa.DateTime(timezone=True)),
        sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint("source_kind IN ('FARMER','SALARY')", name='ck_payout_source'))
    op.create_index('ix_payout_dairy_source','bank_payout_batches',['dairy_id','source_kind','source_id'])
    op.create_index('uq_payout_root','bank_payout_batches',['dairy_id','source_kind','source_id'],unique=True,
                    postgresql_where=sa.text('parent_id IS NULL'),sqlite_where=sa.text('parent_id IS NULL'))
    op.create_table('bank_payout_rows',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('batch_id', sa.Integer(), sa.ForeignKey('bank_payout_batches.id'), nullable=False),
        sa.Column('obligation', sa.String(80), nullable=False),
        sa.Column('farmer_id', sa.Integer(), sa.ForeignKey('customers.id')),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('amount', sa.Numeric(14,2), nullable=False),
        sa.Column('reference', sa.String(24), nullable=False, unique=True),
        sa.Column('details_encrypted',sa.Text(),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),
        sa.Column('utr',sa.String(120)),
        sa.Column('reason',sa.String(255)),
        sa.Column('previous_id',sa.Integer(),sa.ForeignKey('bank_payout_rows.id'),unique=True),
        sa.UniqueConstraint('batch_id','obligation',name='uq_payout_batch_obligation'),
        sa.CheckConstraint('amount > 0',name='ck_payout_amount'),
        sa.CheckConstraint("status IN ('GENERATED','SUBMITTED','OWNER_CONFIRMED','PAID','FAILED')",name='ck_payout_status'))
    op.create_index('ix_bank_payout_rows_batch_id','bank_payout_rows',['batch_id'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM bank_payout_batches')).scalar():
        raise RuntimeError('Cannot downgrade: bank payout history exists')
    op.drop_table('bank_payout_rows')
    op.drop_table('bank_payout_batches')
    op.drop_table('bank_payout_profiles')
