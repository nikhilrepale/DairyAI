"""Individual collection, quality, pricing, notification and farmer identity.

Revision ID: a1e7d3110b90
Revises: c6a93d8ae142
"""
from alembic import op
import sqlalchemy as sa

revision = 'a1e7d3110b90'
down_revision = 'c6a93d8ae142'
branch_labels = None
depends_on = None


def _membership_constraint(name):
    return sa.CheckConstraint(
        "role IN ('OWNER', 'MANAGER', 'OPERATOR', 'COLLECTOR', 'TESTER', 'FARMER')",
        name=name,
    )


def upgrade():
    with op.batch_alter_table('dairy_memberships') as batch:
        batch.drop_constraint('ck_dairy_membership_role', type_='check')
        batch.create_check_constraint(
            'ck_dairy_membership_role',
            "role IN ('OWNER', 'MANAGER', 'OPERATOR', 'COLLECTOR', 'TESTER', 'FARMER')"
        )
    op.create_table('v3_farmer_logins',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('dairy_id', sa.Integer, sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('farmer_id', sa.Integer, sa.ForeignKey('customers.id'), nullable=False),
        sa.UniqueConstraint('dairy_id','user_id',name='uq_v3_farmer_user'),
        sa.UniqueConstraint('dairy_id','farmer_id',name='uq_v3_farmer_customer'),
    )
    op.create_table('v3_milk_collections',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('collector_id',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.Column('collection_date',sa.Date,nullable=False),
        sa.Column('shift',sa.String(8),nullable=False),
        sa.Column('milk_type',sa.String(12),nullable=False),
        sa.Column('quantity_litres',sa.Numeric(10,3),nullable=False),
        sa.Column('client_request_id',sa.String(64),nullable=False),
        sa.Column('state',sa.String(20),nullable=False),
        sa.Column('version',sa.Integer,nullable=False,server_default='1'),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('dairy_id','client_request_id',name='uq_v3_collection_request'),
        sa.UniqueConstraint('dairy_id','farmer_id','collection_date','shift','milk_type',name='uq_v3_farmer_shift_milk'),
        sa.CheckConstraint("shift IN ('morning','evening')",name='ck_v3_collection_shift'),
        sa.CheckConstraint("milk_type IN ('cow','buffalo')",name='ck_v3_collection_milk_type'),
        sa.CheckConstraint('quantity_litres > 0',name='ck_v3_collection_quantity'),
    )
    op.create_index('idx_v3_farmer_recent','v3_milk_collections',['dairy_id','farmer_id','collection_date','shift'])
    op.create_index('idx_v3_dairy_day','v3_milk_collections',['dairy_id','collection_date','state'])
    op.create_table('v3_quality_tests',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('collection_id',sa.Integer,sa.ForeignKey('v3_milk_collections.id'),nullable=False,unique=True),
        sa.Column('fat',sa.Numeric(6,3),nullable=False),
        sa.Column('snf',sa.Numeric(6,3),nullable=False),
        sa.Column('tested_by',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.Column('approved_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.CheckConstraint('fat > 0 AND fat <= 15 AND snf > 0 AND snf <= 20',name='ck_v3_quality_ranges'),
    )
    op.create_table('v3_milk_valuations',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('collection_id',sa.Integer,sa.ForeignKey('v3_milk_collections.id'),nullable=False,unique=True),
        sa.Column('quality_test_id',sa.Integer,sa.ForeignKey('v3_quality_tests.id'),nullable=False,unique=True),
        sa.Column('rate_chart_id',sa.Integer,sa.ForeignKey('milk_rate_charts.id'),nullable=False),
        sa.Column('rate_per_litre',sa.Numeric(12,4),nullable=False),
        sa.Column('amount',sa.Numeric(14,2),nullable=False),
        sa.Column('calculated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
    )
    op.create_table('v3_notifications',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('collection_id',sa.Integer,sa.ForeignKey('v3_milk_collections.id'),nullable=False),
        sa.Column('kind',sa.String(32),nullable=False),
        sa.Column('title',sa.String(160),nullable=False),
        sa.Column('message',sa.String(300),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('collection_id','kind',name='uq_v3_collection_notification'),
    )
    op.create_index('idx_v3_notifications_farmer','v3_notifications',['dairy_id','farmer_id','id'])
    op.create_table('v3_outbox_events',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('notification_id',sa.Integer,sa.ForeignKey('v3_notifications.id'),nullable=False,unique=True),
        sa.Column('event_type',sa.String(32),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('delivered_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('attempts',sa.Integer,nullable=False,server_default='0'),
    )
    op.create_index('idx_v3_outbox_pending','v3_outbox_events',['delivered_at','id'])


def downgrade():
    for ix,table in (
        ('idx_v3_outbox_pending','v3_outbox_events'),
        ('idx_v3_notifications_farmer','v3_notifications'),
        ('idx_v3_dairy_day','v3_milk_collections'),
        ('idx_v3_farmer_recent','v3_milk_collections'),
    ):
        op.drop_index(ix,table_name=table)
    for table in ('v3_outbox_events','v3_notifications','v3_milk_valuations',
                  'v3_quality_tests','v3_milk_collections','v3_farmer_logins'):
        op.drop_table(table)
    with op.batch_alter_table('dairy_memberships') as batch:
        batch.drop_constraint('ck_dairy_membership_role',type_='check')
        batch.create_check_constraint('ck_dairy_membership_role',"role IN ('OWNER','MANAGER','OPERATOR')")
