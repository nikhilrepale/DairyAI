"""Optional WhatsApp contact on farmer master register.

Revision ID: f73a9c514e60
Revises: d4c92671ad50
"""
from alembic import op
import sqlalchemy as sa

revision = 'f73a9c514e60'
down_revision = 'd4c92671ad50'
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table('customers') as batch:
        batch.add_column(sa.Column('whatsapp_phone', sa.String(length=20), nullable=True))

def downgrade():
    with op.batch_alter_table('customers') as batch:
        batch.drop_column('whatsapp_phone')
