"""Role-specific installation handoff and renewable PIN sessions."""
from alembic import op
import sqlalchemy as sa

revision = 'a45900000001'
down_revision = 'a45800000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('device_auth_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('password_version', sa.String(64), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('previous_hash', sa.String(64)),
        sa.Column('rotated_at', sa.DateTime(timezone=True)),
        sa.Column('idle_until', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True)))
    op.create_index('ix_device_auth_sessions_user_id', 'device_auth_sessions', ['user_id'])
    op.create_index('ix_device_auth_sessions_previous_hash', 'device_auth_sessions', ['previous_hash'])
    op.create_table('app_install_handoffs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('staff_invite_id', sa.Integer(), sa.ForeignKey('staff_activation_invites.id')),
        sa.Column('farmer_invite_id', sa.Integer(), sa.ForeignKey('farmer_invites.id')),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('code_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True)))
    op.create_index('ix_app_install_handoffs_staff_invite_id', 'app_install_handoffs', ['staff_invite_id'])
    op.create_index('ix_app_install_handoffs_farmer_invite_id', 'app_install_handoffs', ['farmer_invite_id'])


def downgrade():
    op.drop_table('app_install_handoffs')
    op.drop_table('device_auth_sessions')
