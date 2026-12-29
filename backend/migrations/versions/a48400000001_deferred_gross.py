"""Gross-rate Diwali withholding and auditable award liability, without backfill."""
from alembic import op
import sqlalchemy as sa

revision = 'a48400000001'
down_revision = 'a48300000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('scan_rows', sa.Column('bakshis_withheld', sa.Numeric(14, 2), nullable=True))
    # SQLite cannot ADD a foreign-key constraint with ALTER TABLE. Preserve
    # the original PostgreSQL operations and use a batch table rebuild only
    # for SQLite fresh installs/replays (already-upgraded DBs never rerun this).
    for table, constraint in (('scan_rows', 'fk_scan_settled_bill'),
                              ('v3_milk_collections', 'fk_v3_settled_bill')):
        if op.get_bind().dialect.name == 'sqlite':
            with op.batch_alter_table(table) as batch:
                batch.add_column(sa.Column('settled_bill_id', sa.Integer(), nullable=True))
                batch.create_foreign_key(constraint, 'customer_bills', ['settled_bill_id'], ['id'])
        else:
            op.add_column(table, sa.Column('settled_bill_id', sa.Integer(),
                                         sa.ForeignKey('customer_bills.id', name=constraint), nullable=True))
    op.add_column('milk_bonus_awards', sa.Column('deferred_amount_snapshot', sa.Numeric(14, 2), nullable=True))


def downgrade():
    raise RuntimeError('Keep frozen settlement metadata; roll back code only.')
