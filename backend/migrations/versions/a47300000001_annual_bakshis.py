"""Separate new annual bonus from historical reserves; freeze draft litres."""
from alembic import op
import sqlalchemy as sa

revision = 'a47300000001'
down_revision = 'a47200000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('v3_milk_valuations', sa.Column('bakshis_rate_adjustment', sa.Numeric(12, 4), nullable=True))
    op.add_column('scan_rows', sa.Column('bakshis_mode', sa.String(12), nullable=True))
    op.add_column('scan_rows', sa.Column('bakshis_rate_adjustment', sa.Numeric(12, 4), nullable=True))
    op.add_column('settlement_credit_drafts', sa.Column('eligible_litres_snapshot', sa.Numeric(14, 4), nullable=True))


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM v3_milk_valuations WHERE bakshis_rate_adjustment IS NOT NULL")).scalar() or bind.execute(sa.text("SELECT COUNT(*) FROM scan_rows WHERE bakshis_rate_adjustment IS NOT NULL")).scalar() or bind.execute(sa.text("SELECT COUNT(*) FROM settlement_credit_drafts WHERE eligible_litres_snapshot IS NOT NULL")).scalar():
        raise RuntimeError('Cannot downgrade: v473 pricing or bonus drafts exist')
    op.drop_column('scan_rows', 'bakshis_mode')
    op.drop_column('scan_rows', 'bakshis_rate_adjustment')
    op.drop_column('settlement_credit_drafts', 'eligible_litres_snapshot')
    op.drop_column('v3_milk_valuations', 'bakshis_rate_adjustment')
