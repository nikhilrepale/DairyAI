"""Record owner-reported payout exceptions without changing bank results."""
from alembic import op
import sqlalchemy as sa

revision = 'a50300000001'
down_revision = 'a50100000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bank_payout_rows', sa.Column('owner_failed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM bank_payout_rows WHERE owner_failed_at IS NOT NULL')).scalar():
        raise RuntimeError('Cannot discard owner-reported payment exceptions')
    op.drop_column('bank_payout_rows', 'owner_failed_at')
