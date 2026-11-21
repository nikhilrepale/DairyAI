"""Preserve cancelled feed receipts and the user who authorized each void.

Revision ID: e5b31c7a2408
Revises: d28b7cf39b41
"""
from alembic import op
import sqlalchemy as sa

revision = 'e5b31c7a2408'
down_revision = 'd28b7cf39b41'
branch_labels = None
depends_on = None


def upgrade():
    # Batch mode handles SQLite development databases as well as PostgreSQL.
    with op.batch_alter_table('feed_sales') as batch:
        batch.add_column(sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('voided_by', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('void_reason', sa.String(length=200), nullable=True))
        batch.create_foreign_key('fk_feed_sales_voided_by', 'users', ['voided_by'], ['id'])


def downgrade():
    # Do not destroy an audit record for a sale that has been voided.
    existing = op.get_bind().execute(sa.text(
        'SELECT 1 FROM feed_sales WHERE voided_at IS NOT NULL LIMIT 1')).first()
    if existing:
        raise RuntimeError('Cannot downgrade while voided feed receipts exist; preserve their audit history')
    with op.batch_alter_table('feed_sales') as batch:
        batch.drop_constraint('fk_feed_sales_voided_by', type_='foreignkey')
        batch.drop_column('void_reason')
        batch.drop_column('voided_by')
        batch.drop_column('voided_at')
