"""Operational supplier status, explicit no-milk markers and short undo receipts."""
from alembic import op
import sqlalchemy as sa

revision = 'a48600000001'
down_revision = 'a48400000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'milk_supply_rules',
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), primary_key=True),
        sa.Column('farmer_id', sa.Integer(), sa.ForeignKey('customers.id'), primary_key=True),
        sa.Column('effective_from', sa.Date(), primary_key=True),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('morning', sa.Boolean(), nullable=False),
        sa.Column('evening', sa.Boolean(), nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE','PAUSED','LEFT')", name='ck_milk_supply_status'))
    op.create_table(
        'milk_no_supply',
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), primary_key=True),
        sa.Column('farmer_id', sa.Integer(), sa.ForeignKey('customers.id'), primary_key=True),
        sa.Column('collection_date', sa.Date(), primary_key=True),
        sa.Column('shift', sa.String(8), primary_key=True),
        sa.CheckConstraint("shift IN ('morning','evening')", name='ck_no_supply_shift'))
    op.create_table(
        'register_milk_undo',
        sa.Column('token', sa.String(36), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False))
    op.create_index('ix_register_milk_undo_dairy_id','register_milk_undo',['dairy_id'])
    op.create_index('ix_register_milk_undo_expires_at','register_milk_undo',['expires_at'])


def downgrade():
    op.drop_table('register_milk_undo')
    op.drop_table('milk_no_supply')
    op.drop_table('milk_supply_rules')
