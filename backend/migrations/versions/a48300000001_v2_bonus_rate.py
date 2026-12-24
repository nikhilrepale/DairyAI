"""Freeze the full Bakshis premium for newly calculated V2 milk rows."""
from alembic import op
import sqlalchemy as sa

revision = 'a48300000001'
down_revision = 'a48200000001'
branch_labels = None
depends_on = None


def upgrade():
    # Never infer a premium for historical gross-chart entries.
    op.add_column('scan_rows', sa.Column('bakshis_rate', sa.Numeric(12, 4), nullable=True))


def downgrade():
    raise RuntimeError('Keep frozen milk pricing metadata; roll back code only.')
