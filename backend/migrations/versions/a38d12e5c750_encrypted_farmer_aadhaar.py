"""Encrypt optional full Aadhaar with the configured bank encryption key.

Revision ID: a38d12e5c750
Revises: c021f57a81b2
"""
from alembic import op
import sqlalchemy as sa

revision = 'a38d12e5c750'
down_revision = 'c021f57a81b2'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('farmer_master_profiles', sa.Column('aadhaar_encrypted', sa.Text(), nullable=True))


def downgrade():
    # Dropping encrypted identity data is intentional when rolling back this migration.
    op.drop_column('farmer_master_profiles', 'aadhaar_encrypted')
