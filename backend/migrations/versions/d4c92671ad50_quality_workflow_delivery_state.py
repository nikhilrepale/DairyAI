"""Separate milk quality preparation from farmer notification delivery.

Revision ID: d4c92671ad50
Revises: b49d2a77c233
"""
from alembic import op
import sqlalchemy as sa

revision = 'd4c92671ad50'
down_revision = 'b49d2a77c233'
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table('v3_milk_collections') as batch:
        batch.add_column(sa.Column('delivery_state', sa.String(length=12), nullable=False, server_default='CHECK'))
        batch.create_index('idx_v3_workflow', ['dairy_id','delivery_state','collection_date','center_id','shift'])
    # Existing PRICED records generated a notification at approval; never resend them as unsent.
    op.execute("UPDATE v3_milk_collections SET delivery_state='SENT' WHERE state='PRICED'")

def downgrade():
    with op.batch_alter_table('v3_milk_collections') as batch:
        batch.drop_index('idx_v3_workflow')
        batch.drop_column('delivery_state')
