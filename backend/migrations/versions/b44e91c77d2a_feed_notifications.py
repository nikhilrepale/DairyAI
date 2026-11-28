"""Farmer feed notifications through the durable FCM outbox.

Revision ID: b44e91c77d2a
Revises: f0a237fe4c11
"""
from alembic import op
import sqlalchemy as sa

revision = 'b44e91c77d2a'
down_revision = 'f0a237fe4c11'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column('v3_notifications', 'collection_id',
                    existing_type=sa.Integer(), nullable=True)
    op.add_column('v3_notifications', sa.Column('feed_sale_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_v3_notices_feed_sale', 'v3_notifications',
                          'feed_sales', ['feed_sale_id'], ['id'])
    op.create_check_constraint('ck_v3_notice_one_source', 'v3_notifications',
        '(collection_id IS NOT NULL AND feed_sale_id IS NULL) OR '
        '(collection_id IS NULL AND feed_sale_id IS NOT NULL)')


def downgrade():
    raise RuntimeError('Back up and reconcile feed notifications before downgrading')
