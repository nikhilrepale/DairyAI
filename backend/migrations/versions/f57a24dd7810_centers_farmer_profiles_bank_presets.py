"""Center assignments, farmer master details and saved bank branches.
Revision ID: f57a24dd7810
Revises: a1e7d3110b90
"""
from alembic import op
import sqlalchemy as sa

revision='f57a24dd7810'
down_revision='a1e7d3110b90'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('dairy_centers',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('code',sa.String(32),nullable=False),
        sa.Column('name',sa.String(120),nullable=False),
        sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()),
        sa.UniqueConstraint('dairy_id','code',name='uq_dairy_center_code'))
    op.create_index('ix_dairy_centers_dairy_id','dairy_centers',['dairy_id'])
    op.create_table('center_collectors',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('center_id',sa.Integer,sa.ForeignKey('dairy_centers.id'),nullable=False),
        sa.Column('user_id',sa.Integer,sa.ForeignKey('users.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','user_id',name='uq_collector_single_center'))
    op.create_index('ix_center_collectors_center','center_collectors',['dairy_id','center_id'])
    op.create_table('center_farmers',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('center_id',sa.Integer,sa.ForeignKey('dairy_centers.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False),
        sa.UniqueConstraint('dairy_id','farmer_id',name='uq_farmer_single_center'))
    op.create_index('ix_center_farmers_center','center_farmers',['dairy_id','center_id','farmer_id'])
    op.create_table('farmer_master_profiles',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('govt_farmer_id',sa.String(70),nullable=True),
        sa.Column('milk_category',sa.String(12),nullable=False,server_default='COW1'),
        sa.Column('bachat_per_litre',sa.Numeric(10,3),nullable=False,server_default='0'),
        sa.Column('pan_encrypted',sa.Text,nullable=True),
        sa.Column('aadhaar_last4',sa.String(4),nullable=True),
        sa.Column('verified',sa.Boolean,nullable=False,server_default=sa.false()),
        sa.UniqueConstraint('dairy_id','farmer_id',name='uq_farmer_profile'),
        sa.CheckConstraint("milk_category IN ('COW1','COW2','BUFFALO')",name='ck_farmer_category'),
        sa.CheckConstraint('bachat_per_litre >= 0',name='ck_farmer_bachat'))
    op.create_table('farmer_cow_ids',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer,sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('cow_id',sa.String(70),nullable=False),
        sa.UniqueConstraint('dairy_id','farmer_id','cow_id',name='uq_farmer_cow_id'))
    op.create_table('dairy_bank_branches',
        sa.Column('id',sa.Integer,primary_key=True),
        sa.Column('dairy_id',sa.Integer,sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('bank_name',sa.String(120),nullable=False),
        sa.Column('branch_name',sa.String(120),nullable=False,server_default=''),
        sa.Column('ifsc',sa.String(11),nullable=False),
        sa.UniqueConstraint('dairy_id','ifsc',name='uq_dairy_bank_branch_ifsc'))
    op.create_index('ix_bank_branch_lookup','dairy_bank_branches',['dairy_id','bank_name','branch_name'])
    # Existing V3 collections remain valid; newly saved records include center where assigned.
    with op.batch_alter_table('v3_milk_collections') as batch:
        batch.add_column(sa.Column('center_id',sa.Integer,sa.ForeignKey('dairy_centers.id',name='fk_v3_collection_center'),nullable=True))
    op.create_index('idx_v3_center_day','v3_milk_collections',['dairy_id','center_id','collection_date'])
    op.create_index('ix_customers_dairy_name','customers',['dairy_id','name'])
    if op.get_bind().dialect.name=='postgresql':
        op.execute('CREATE INDEX ix_customers_dairy_code_prefix ON customers (dairy_id, code varchar_pattern_ops)')


def downgrade():
    if op.get_bind().dialect.name=='postgresql':
        op.execute('DROP INDEX IF EXISTS ix_customers_dairy_code_prefix')
    op.drop_index('ix_customers_dairy_name',table_name='customers')
    op.drop_index('idx_v3_center_day',table_name='v3_milk_collections')
    with op.batch_alter_table('v3_milk_collections') as batch:
        batch.drop_column('center_id')
    op.drop_index('ix_bank_branch_lookup',table_name='dairy_bank_branches')
    op.drop_table('dairy_bank_branches')
    op.drop_table('farmer_cow_ids')
    op.drop_table('farmer_master_profiles')
    op.drop_index('ix_center_farmers_center',table_name='center_farmers')
    op.drop_table('center_farmers')
    op.drop_index('ix_center_collectors_center',table_name='center_collectors')
    op.drop_table('center_collectors')
    op.drop_index('ix_dairy_centers_dairy_id',table_name='dairy_centers')
    op.drop_table('dairy_centers')
