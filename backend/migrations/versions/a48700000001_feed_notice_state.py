"""Separate new feed sales from farmer message delivery."""
from alembic import op
import sqlalchemy as sa

revision = 'a48700000001'
down_revision = 'a48600000001'
branch_labels = None
depends_on = None


def upgrade():
    # Existing sales may already have notified the farmer. Never requeue them.
    op.add_column('feed_sales', sa.Column('notice_state', sa.String(12),
                                           nullable=False, server_default='SENT'))


def downgrade():
    op.drop_column('feed_sales', 'notice_state')
