"""Farmer OTP, invitations and rotating refresh sessions.

Revision ID: f64b6a21e1f0
Revises: e53d4b9c7a12
"""
from alembic import op
import sqlalchemy as sa

revision = 'f64b6a21e1f0'
down_revision = 'e53d4b9c7a12'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('farmer_invites',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('expires_at',sa.DateTime(),nullable=False),
        sa.Column('used_at',sa.DateTime()),
        sa.Column('created_by',sa.Integer(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_farmer_invites_dairy_id','farmer_invites',['dairy_id'])
    op.create_index('ix_farmer_invites_farmer_id','farmer_invites',['farmer_id'])
    op.create_table('farmer_otp_challenges',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('phone',sa.String(10),nullable=False),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('invite_id',sa.Integer(),sa.ForeignKey('farmer_invites.id')),
        sa.Column('code_hash',sa.String(64),nullable=False),
        sa.Column('issued_at',sa.DateTime(),nullable=False),
        sa.Column('expires_at',sa.DateTime(),nullable=False),
        sa.Column('attempts',sa.Integer(),nullable=False,server_default='0'),
        sa.Column('consumed_at',sa.DateTime()))
    op.create_index('ix_farmer_otp_challenges_phone','farmer_otp_challenges',['phone'])
    op.create_table('farmer_refresh_sessions',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('user_id',sa.Integer(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('expires_at',sa.DateTime(),nullable=False),
        sa.Column('revoked_at',sa.DateTime()),
        sa.Column('created_at',sa.DateTime(),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_farmer_refresh_sessions_dairy_id','farmer_refresh_sessions',['dairy_id'])


def downgrade():
    op.drop_index('ix_farmer_refresh_sessions_dairy_id',table_name='farmer_refresh_sessions')
    op.drop_table('farmer_refresh_sessions')
    op.drop_index('ix_farmer_otp_challenges_phone',table_name='farmer_otp_challenges')
    op.drop_table('farmer_otp_challenges')
    op.drop_index('ix_farmer_invites_farmer_id',table_name='farmer_invites')
    op.drop_index('ix_farmer_invites_dairy_id',table_name='farmer_invites')
    op.drop_table('farmer_invites')
