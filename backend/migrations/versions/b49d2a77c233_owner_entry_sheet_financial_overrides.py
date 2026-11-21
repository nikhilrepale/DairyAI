"""Per-farmer effective-dated savings/interest settings and edit version.

Revision ID: b49d2a77c233
Revises: f57a24dd7810
"""
from alembic import op
import sqlalchemy as sa
revision = 'b49d2a77c233'
down_revision = 'f57a24dd7810'
branch_labels = None
depends_on = None

def upgrade():
    # Batch mode works in SQLite dev as well as PostgreSQL production.
    with op.batch_alter_table('farmer_master_profiles') as batch:
        batch.add_column(sa.Column('annual_interest_rate', sa.Numeric(8,4), nullable=True))
        batch.add_column(sa.Column('financial_effective_from', sa.Date(), nullable=True))
        batch.add_column(sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
        batch.create_check_constraint('ck_farmer_interest_override',
                                      'annual_interest_rate IS NULL OR (annual_interest_rate >= 0 AND annual_interest_rate <= 100)')

def downgrade():
    with op.batch_alter_table('farmer_master_profiles') as batch:
        batch.drop_constraint('ck_farmer_interest_override',type_='check')
        batch.drop_column('version')
        batch.drop_column('financial_effective_from')
        batch.drop_column('annual_interest_rate')
