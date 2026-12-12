"""Referral attribution and effective dated owner reward."""
from alembic import op
import sqlalchemy as sa
revision = 'a42600000001'
down_revision = 'a41900000001'
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table('dairies') as batch:
        batch.add_column(sa.Column('referred_by_dairy_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('referral_completed_on', sa.Date(), nullable=True))
        batch.add_column(sa.Column('referral_discount_from', sa.Date(), nullable=True))
        batch.create_foreign_key('fk_dairy_referrer', 'dairies', ['referred_by_dairy_id'], ['id'])

def downgrade():
    with op.batch_alter_table('dairies') as batch:
        batch.drop_constraint('fk_dairy_referrer', type_='foreignkey')
        for name in ('referral_discount_from','referral_completed_on','referred_by_dairy_id'):
            batch.drop_column(name)
