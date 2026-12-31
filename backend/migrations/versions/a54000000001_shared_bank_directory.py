"""Shared public IFSC directory and per-dairy legacy cache backfill marker."""
from alembic import op
import sqlalchemy as sa

revision = 'a54000000001'
down_revision = 'a53300000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bank_payment_exports',sa.Column('automatic_routing',sa.Boolean(),nullable=True))
    op.add_column('salary_runs',sa.Column('automatic_routing',sa.Boolean(),nullable=True))
    op.create_table('bank_directory_branches',
        sa.Column('ifsc',sa.String(11),primary_key=True),
        sa.Column('bank_name',sa.String(120),nullable=False),
        sa.Column('branch_name',sa.String(120),nullable=False),
        sa.Column('bank_key',sa.String(120),nullable=False),
        sa.Column('source',sa.String(255),nullable=False))
    op.create_table('dairy_bank_directory_states',
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),primary_key=True))


def downgrade():
    op.drop_column('salary_runs','automatic_routing')
    op.drop_column('bank_payment_exports','automatic_routing')
    op.drop_table('dairy_bank_directory_states')
    op.drop_table('bank_directory_branches')
