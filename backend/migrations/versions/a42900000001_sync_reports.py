"""Durable batch acknowledgements and bounded report jobs.

Only new-table primary keys; no new indexes on existing hot tables.
"""
from alembic import op
import sqlalchemy as sa

revision = 'a42900000001'
down_revision = 'a42600000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('v3_milk_collections', sa.Column('client_payload_sha256', sa.String(64), nullable=True))
    op.create_table('milk_sync_receipts',
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), primary_key=True),
        sa.Column('request_id', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('payload_sha256', sa.String(64), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table('report_jobs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('parameters', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True)),
        sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.Column('claim_id', sa.String(36)),
        sa.Column('error', sa.String(200)),
        sa.Column('output', sa.LargeBinary()),
        sa.Column('media_type', sa.String(100)),
        sa.Column('disposition', sa.String(240)))


def downgrade():
    op.drop_table('report_jobs')
    op.drop_table('milk_sync_receipts')
    op.drop_column('v3_milk_collections','client_payload_sha256')
