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
    # Batch mode is required by SQLite, where ALTER COLUMN and ADD CONSTRAINT
    # are unavailable. It also keeps the same schema change on PostgreSQL.
    with op.batch_alter_table('v3_notifications') as batch:
        batch.alter_column('collection_id', existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column('feed_sale_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_v3_notices_feed_sale', 'feed_sales',
                                 ['feed_sale_id'], ['id'])
        batch.create_check_constraint('ck_v3_notice_one_source',
            '(collection_id IS NOT NULL AND feed_sale_id IS NULL) OR '
            '(collection_id IS NULL AND feed_sale_id IS NOT NULL)')


def downgrade():
    raise RuntimeError('Back up and reconcile feed notifications before downgrading')
