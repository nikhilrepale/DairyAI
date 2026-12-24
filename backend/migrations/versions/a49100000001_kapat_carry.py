"""Future-dated snapshots of inherited farmer Anamat rates."""
from alembic import op
import sqlalchemy as sa

revision = "a49100000001"
down_revision = "a49000000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("dairy_kapat_farmer_carry",
        sa.Column("dairy_id", sa.Integer(), sa.ForeignKey("dairies.id"), primary_key=True),
        sa.Column("farmer_id", sa.Integer(), sa.ForeignKey("customers.id"), primary_key=True),
        sa.Column("effective_from", sa.Date(), primary_key=True),
        sa.Column("cow_rate", sa.Numeric(12,4), nullable=False),
        sa.Column("buffalo_rate", sa.Numeric(12,4), nullable=False))


def downgrade():
    op.drop_table("dairy_kapat_farmer_carry")
