from alembic import op
import sqlalchemy as sa
revision = 'a41900000001'
down_revision = 'a41500000001'
branch_labels = None
depends_on = None

def upgrade():
    predicate = sa.text("state = 'RECEIVED' OR (state = 'PRICED' AND delivery_state IN ('READY','CHECK'))")
    op.create_index('idx_v3_pending_only', 'v3_milk_collections', ['dairy_id','id'], postgresql_where=predicate, sqlite_where=predicate)

def downgrade():
    op.drop_index('idx_v3_pending_only', table_name='v3_milk_collections')
