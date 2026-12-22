"""Dairy-specific deduction recovery priority; settlement balances stay in snapshots."""
from alembic import op
import sqlalchemy as sa

revision = 'a45800000001'
down_revision = 'a44900000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('dairies', sa.Column('recovery_priority', sa.JSON(), nullable=True))


def downgrade():
    # A pre-v458 backend cannot understand the outstanding lots in new bills.
    # Require backup/restore instead of silently reclassifying unpaid dues.
    bills = sa.table('customer_bills', sa.column('snapshot', sa.JSON()))
    for snapshot in op.get_bind().execute(sa.select(bills.c.snapshot)).scalars():
        if (snapshot or {}).get('recovery', {}).get('version') == 458:
            raise RuntimeError('Cannot downgrade after v458 settlements; restore pre-upgrade backup')
    op.drop_column('dairies', 'recovery_priority')
