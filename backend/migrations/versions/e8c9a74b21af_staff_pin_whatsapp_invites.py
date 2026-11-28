"""Owner / collector one-time WhatsApp PIN activation.

Revision ID: e8c9a74b21af
Revises: d8f022f0c001
"""
from alembic import op
import sqlalchemy as sa

revision = 'e8c9a74b21af'
down_revision = 'd8f022f0c001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'staff_activation_invites',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('OWNER','COLLECTOR')", name='ck_staff_invite_role'),
    )
    op.create_index('ix_staff_activation_dairy', 'staff_activation_invites', ['dairy_id'])
    op.create_index('ix_staff_activation_user', 'staff_activation_invites', ['user_id'])
    op.create_table(
        'staff_pin_states',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, unique=True),
        sa.Column('pin_enabled_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('failed_attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('locked_until', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_staff_pin_user', 'staff_pin_states', ['user_id'])


def downgrade():
    op.drop_index('ix_staff_pin_user', table_name='staff_pin_states')
    op.drop_table('staff_pin_states')
    op.drop_index('ix_staff_activation_user', table_name='staff_activation_invites')
    op.drop_index('ix_staff_activation_dairy', table_name='staff_activation_invites')
    op.drop_table('staff_activation_invites')
