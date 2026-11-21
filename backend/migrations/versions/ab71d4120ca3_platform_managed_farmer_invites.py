"""Platform-managed invitations; bind each invite to its original mobile.

Revision ID: ab71d4120ca3
Revises: f64b6a21e1f0
"""
from alembic import op
import sqlalchemy as sa

revision = 'ab71d4120ca3'
down_revision = 'f64b6a21e1f0'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('farmer_invites') as batch:
        batch.add_column(sa.Column('recipient_phone',sa.String(length=10),nullable=True))
    # Old unbound links cannot satisfy the new phone-snapshot check. Expire them.
    op.execute('UPDATE farmer_invites SET used_at=CURRENT_TIMESTAMP WHERE used_at IS NULL')


def downgrade():
    raise RuntimeError('Downgrade requires a reviewed data backup: invite phone binding is security-sensitive')
