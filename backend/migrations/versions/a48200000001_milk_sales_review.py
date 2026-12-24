"""Add explicit owner review to milk dispatch without deleting historical data."""
from datetime import datetime
from zoneinfo import ZoneInfo
from alembic import op
import sqlalchemy as sa

revision = 'a48200000001'
down_revision = 'a47800000001'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('milk_dispatches') as batch:
        batch.add_column(sa.Column('approval_status', sa.String(12), nullable=False, server_default='PENDING'))
        batch.add_column(sa.Column('submitted_by', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('center_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('approved_by', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('review_note', sa.String(255), nullable=True))
        batch.create_foreign_key('fk_dispatch_submitted_by', 'users', ['submitted_by'], ['id'])
        batch.create_foreign_key('fk_dispatch_center', 'dairy_centers', ['center_id'], ['id'])
        batch.create_foreign_key('fk_dispatch_approved_by', 'users', ['approved_by'], ['id'])
        batch.create_check_constraint('ck_dispatch_approval', "approval_status IN ('PENDING','APPROVED','RETURNED','LEGACY')")
    # Previous versions had no sales approval. Preserve earlier operating reports
    # with an explicit LEGACY status, but require review for today's existing sales.
    today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
    op.get_bind().execute(sa.text("UPDATE milk_dispatches SET approval_status='LEGACY' WHERE dispatch_date < :today"), {'today': today})


def downgrade():
    raise RuntimeError('Keep milk sales approval history; roll back code only.')
