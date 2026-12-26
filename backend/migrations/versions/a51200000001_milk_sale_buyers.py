"""Add a buyer directory without changing any historic milk sale or bill."""
from alembic import op
import sqlalchemy as sa

revision = 'a51200000001'
down_revision = 'a50300000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'milk_sale_buyers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dairy_id', sa.Integer(), sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('name_key', sa.String(640), nullable=False),
        sa.UniqueConstraint('dairy_id', 'name_key', name='uq_milk_sale_buyer_name'),
    )


def downgrade():
    op.drop_table('milk_sale_buyers')
