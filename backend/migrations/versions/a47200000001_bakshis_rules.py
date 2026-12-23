"""Opt-in effective dated bakshis with immutable milk valuation snapshots."""
from alembic import op
import sqlalchemy as sa

revision = 'a47200000001'
down_revision = 'a46200000001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("v3_milk_collections",sa.Column("pending_review",sa.JSON(),nullable=True))
    op.create_table('dairy_bakshis_rules',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('dairy_id', sa.Integer, sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('effective_from', sa.Date, nullable=False),
        sa.Column('per_litre', sa.Numeric(10,4), nullable=False),
        sa.Column('chart_basis', sa.String(8), nullable=False),
        sa.UniqueConstraint('dairy_id','effective_from',name='uq_dairy_bakshis_date'),
        sa.CheckConstraint("chart_basis IN ('BASE','GROSS') AND per_litre >= 0",name='ck_dairy_bakshis_rule'))
    op.create_table('farmer_bakshis_rules',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('dairy_id', sa.Integer, sa.ForeignKey('dairies.id'), nullable=False),
        sa.Column('farmer_id', sa.Integer, sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('effective_from', sa.Date, nullable=False),
        sa.Column('mode', sa.String(12), nullable=False),
        sa.UniqueConstraint('dairy_id','farmer_id','effective_from',name='uq_farmer_bakshis_date'),
        sa.CheckConstraint("mode IN ('NONE','IMMEDIATE','DEFERRED')",name='ck_farmer_bakshis_mode'))
    for name, typ in [('bakshis_mode',sa.String(12)),('bakshis_rate',sa.Numeric(10,4)),
                      ('bakshis_added_to_chart',sa.Boolean()),('bakshis_withheld',sa.Numeric(14,2))]:
        op.add_column('v3_milk_valuations',sa.Column(name,typ,nullable=True))


def downgrade():
    # Dropping financial history would silently destroy accrued balances.
    bind=op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM v3_milk_valuations WHERE bakshis_mode IS NOT NULL")).scalar():
        raise RuntimeError('Cannot downgrade: milk bakshis history exists')
    if bind.execute(sa.text('SELECT COUNT(*) FROM v3_milk_collections WHERE pending_review IS NOT NULL')).scalar():
        raise RuntimeError('Cannot downgrade: milk corrections await review')
    for name in ('bakshis_withheld','bakshis_added_to_chart','bakshis_rate','bakshis_mode'):
        op.drop_column('v3_milk_valuations',name)
    op.drop_column('v3_milk_collections','pending_review')
    op.drop_table('farmer_bakshis_rules')
    op.drop_table('dairy_bakshis_rules')
