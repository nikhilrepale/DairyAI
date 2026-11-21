"""V3.13 bonus allocations, simple dairy broadcasts and collector OTP.

Revision ID: c9130b1a711d
Revises: ab71d4120ca3
"""
from alembic import op
import sqlalchemy as sa

revision = 'c9130b1a711d'
down_revision = 'ab71d4120ca3'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('milk_bonus_awards',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('customer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.Column('kind',sa.String(16),nullable=False),
        sa.Column('description',sa.String(160),nullable=False),
        sa.Column('period_start',sa.Date,nullable=False),sa.Column('period_end',sa.Date,nullable=False),
        sa.Column('payout_start',sa.Date,nullable=False),sa.Column('payout_end',sa.Date,nullable=False),
        sa.Column('per_litre',sa.Numeric(10,4),nullable=False),
        sa.Column('litres_snapshot',sa.Numeric(14,3)),sa.Column('amount_snapshot',sa.Numeric(14,2)),
        sa.Column('status',sa.String(12),nullable=False,server_default='DRAFT'),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.Column('approved_by',sa.Integer,sa.ForeignKey('users.id')),
        sa.Column('approved_at',sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('YEAR_END','SPECIAL')",name='ck_bonus_kind'),
        sa.CheckConstraint("status IN ('DRAFT','APPROVED')",name='ck_bonus_status'),
        sa.CheckConstraint('per_litre >= 0 AND period_end >= period_start AND payout_end >= payout_start',name='ck_bonus_dates_rate'))
    op.create_table('milk_bonus_allocations',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('award_id',sa.Integer,sa.ForeignKey('milk_bonus_awards.id'),nullable=False,index=True),
        sa.Column('scan_row_id',sa.Integer,sa.ForeignKey('scan_rows.id'),nullable=False),
        sa.Column('litres_snapshot',sa.Numeric(14,3),nullable=False),
        sa.UniqueConstraint('dairy_id','scan_row_id',name='uq_bonus_milk_once'),
        sa.CheckConstraint('litres_snapshot > 0',name='ck_bonus_litres_positive'))
    op.create_table('dairy_broadcasts',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('message',sa.String(1000),nullable=False),
        sa.Column('center_id',sa.Integer,sa.ForeignKey('dairy_centers.id')),
        sa.Column('created_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_table('dairy_broadcast_recipients',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('broadcast_id',sa.Integer,sa.ForeignKey('dairy_broadcasts.id'),nullable=False,index=True),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.UniqueConstraint('broadcast_id','farmer_id',name='uq_broadcast_recipient'))
    op.create_table('collector_otp_challenges',
        sa.Column('id',sa.String(64),primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False,index=True),
        sa.Column('user_id',sa.Integer,sa.ForeignKey('users.id'),nullable=False,index=True),
        sa.Column('code_hash',sa.String(64),nullable=False),
        sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('attempts',sa.Integer,nullable=False,server_default='0'),
        sa.Column('used_at',sa.DateTime(timezone=True)),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))


def downgrade():
    # No automatic rollback of frozen rebate allocations / messages or identity challenges.
    raise RuntimeError('V3.13 financial migration requires supervised rollback and reconciled backup')
