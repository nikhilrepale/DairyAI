"""Collector provisional FAT/SNF readings are separate from approved quality tests.

Revision ID: d28b7cf39b41
Revises: c52f9d68e120
"""
from alembic import op
import sqlalchemy as sa
revision = 'd28b7cf39b41'
down_revision = 'c52f9d68e120'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('v3_milk_collections', sa.Column('collector_fat', sa.Numeric(6, 3), nullable=True))
    op.add_column('v3_milk_collections', sa.Column('collector_snf', sa.Numeric(6, 3), nullable=True))

def downgrade():
    op.drop_column('v3_milk_collections', 'collector_snf')
    op.drop_column('v3_milk_collections', 'collector_fat')
