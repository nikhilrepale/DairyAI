"""Repair a missing optional WhatsApp column on inconsistently upgraded DBs.

Revision ID: a87c6d13e492
Revises: f73a9c514e60

Historical V3.7 migration remains unchanged. This follow-up is deliberately
idempotent so a DB whose Alembic version was advanced without the column can
be repaired safely. Database backup and normal alembic upgrade still required.
"""
from alembic import op
import sqlalchemy as sa

revision = 'a87c6d13e492'
down_revision = 'f73a9c514e60'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    cols = {c['name'] for c in sa.inspect(bind).get_columns('customers')}
    if 'whatsapp_phone' not in cols:
        with op.batch_alter_table('customers') as batch:
            batch.add_column(sa.Column('whatsapp_phone', sa.String(length=20), nullable=True))


def downgrade():
    # Do not discard real customer numbers while rolling back a repair.
    pass
