"""Firebase farmer device registrations and per-token delivery receipts.

Revision ID: f0a237fe4c11
Revises: e8c9a74b21af
"""
from alembic import op
import sqlalchemy as sa
revision = 'f0a237fe4c11'
down_revision = 'e8c9a74b21af'
branch_labels = None
depends_on = None


def upgrade():
    # Older DairyAI installs may already have applied manual_fcm_push.sql.
    # Keep the migration safe for those deployments without losing their tokens.
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names())
    if 'dairy_push_tokens' not in existing:
        op.create_table('dairy_push_tokens',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id', ondelete='CASCADE'), nullable=False),
            sa.Column('farmer_id', sa.Integer(), sa.ForeignKey('customers.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('token', sa.String(length=512), nullable=False, unique=True),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    indexes = {x['name'] for x in sa.inspect(op.get_bind()).get_indexes('dairy_push_tokens')}
    if 'ix_dairy_push_farmer' not in indexes:
        op.create_index('ix_dairy_push_farmer', 'dairy_push_tokens', ['dairy_id', 'farmer_id'])
    if 'dairy_push_delivery_receipts' not in existing:
        op.create_table('dairy_push_delivery_receipts',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('notification_id', sa.Integer(), sa.ForeignKey('v3_notifications.id', ondelete='CASCADE'), nullable=False),
            sa.Column('token_id', sa.Integer(), sa.ForeignKey('dairy_push_tokens.id', ondelete='CASCADE'), nullable=False),
            sa.Column('sent_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint('notification_id', 'token_id', name='uq_push_notification_token'))


def downgrade():
    # Preserve registration tokens: older installations may have created the
    # same table using manual_fcm_push.sql before Alembic managed it.
    op.drop_table('dairy_push_delivery_receipts')
