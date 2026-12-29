"""Store immediate feed payment separately from the milk-bill portion."""
from alembic import op
import sqlalchemy as sa

revision = "a53300000001"
down_revision = "a51300000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("feed_sales", sa.Column("received_amount", sa.Numeric(12, 2), nullable=True))


def downgrade():
    # A downgrade after a split would misclassify the bill debt. Refuse it.
    table = sa.table("feed_sales", sa.column("received_amount"), sa.column("total_amount"))
    count = op.get_bind().execute(sa.select(sa.func.count()).select_from(table).where(
        table.c.received_amount > 0, table.c.received_amount < table.c.total_amount)).scalar()
    if count:
        raise RuntimeError("Cannot downgrade while split feed receipts exist")
    op.drop_column("feed_sales", "received_amount")
