"""Audited milk dispatch cancellation."""
from alembic import op
import sqlalchemy as sa
revision = 'a46200000001'
down_revision = 'a45900000001'
branch_labels = None
depends_on = None
def upgrade():
    op.add_column('milk_dispatches',sa.Column('voided_at',sa.DateTime(timezone=True),nullable=True))
def downgrade():
    op.drop_column('milk_dispatches','voided_at')
