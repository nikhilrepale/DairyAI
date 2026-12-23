"""Add effective-dated farmer Anamat agreements without modifying milk or bills."""
from alembic import op
import sqlalchemy as sa

revision = 'a47800000001'
down_revision = 'a47300000001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('farmer_anamat_rules',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('farmer_id',sa.Integer(),sa.ForeignKey('customers.id'),nullable=False),
        sa.Column('effective_from',sa.Date(),nullable=False),
        sa.Column('per_litre',sa.Numeric(10,3),nullable=False),
        sa.UniqueConstraint('dairy_id','farmer_id','effective_from',name='uq_farmer_anamat_date'),
        sa.CheckConstraint('per_litre >= 0',name='ck_farmer_anamat_rate'))
    # Preserve the pre-upgrade calculation for positive legacy farmer overrides.
    # Legacy zero continues to fall back to the dairy policy until explicitly changed.
    op.execute(sa.text("""INSERT INTO farmer_anamat_rules
         (dairy_id,farmer_id,effective_from,per_litre)
         SELECT dairy_id,farmer_id,COALESCE(financial_effective_from,CAST('1900-01-01' AS DATE)),bachat_per_litre
         FROM farmer_master_profiles WHERE bachat_per_litre > 0""") if op.get_bind().dialect.name != 'sqlite' else
         sa.text("""INSERT INTO farmer_anamat_rules (dairy_id,farmer_id,effective_from,per_litre)
         SELECT dairy_id,farmer_id,COALESCE(financial_effective_from,'1900-01-01'),bachat_per_litre
         FROM farmer_master_profiles WHERE bachat_per_litre > 0"""))


def downgrade():
    # The new table contains financial history. Never silently discard it.
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM farmer_anamat_rules')).scalar():
        raise RuntimeError('Cannot discard farmer Anamat history; retain the additive migration')
    op.drop_table('farmer_anamat_rules')
