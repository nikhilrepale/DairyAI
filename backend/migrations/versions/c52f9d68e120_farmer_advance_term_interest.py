"""Separate per-billing-term farmer advance interest from historical annual rate.

Revision ID: c52f9d68e120
Revises: b49d2a77c233
"""
from alembic import op
import sqlalchemy as sa

revision = 'c52f9d68e120'
down_revision = 'b49d2a77c233'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('farmer_master_profiles') as batch:
        batch.add_column(sa.Column('term_interest_rate', sa.Numeric(8, 4), nullable=True))
        batch.create_check_constraint(
            'ck_farmer_advance_term_interest',
            'term_interest_rate IS NULL OR (term_interest_rate >= 0 AND term_interest_rate <= 100)',
        )


def downgrade():
    with op.batch_alter_table('farmer_master_profiles') as batch:
        batch.drop_constraint('ck_farmer_advance_term_interest', type_='check')
        batch.drop_column('term_interest_rate')
