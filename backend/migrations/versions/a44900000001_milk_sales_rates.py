"""Independent purchase/sale charts and priced milk dispatch metadata."""
from alembic import op
import sqlalchemy as sa

revision = 'a44900000001'
down_revision = 'a44700000001'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('milk_rate_charts') as batch:
        batch.add_column(sa.Column('purpose', sa.String(12), nullable=False, server_default='PURCHASE'))
        batch.create_check_constraint('ck_milk_rate_chart_purpose', "purpose IN ('PURCHASE','SALE')")
    with op.batch_alter_table('milk_dispatches') as batch:
        batch.add_column(sa.Column('shift', sa.String(8)))
        batch.add_column(sa.Column('milk_type', sa.String(20)))
        batch.add_column(sa.Column('fat', sa.Numeric(8,4)))
        batch.add_column(sa.Column('snf', sa.Numeric(8,4)))
        batch.add_column(sa.Column('rate_per_litre', sa.Numeric(12,4)))
        batch.add_column(sa.Column('rate_chart_id', sa.Integer()))
        batch.create_foreign_key('fk_dispatch_rate_chart','milk_rate_charts',['rate_chart_id'],['id'])
        batch.add_column(sa.Column('request_id', sa.String(64)))
        batch.add_column(sa.Column('request_fingerprint', sa.String(64)))
        batch.add_column(sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
        batch.create_check_constraint('ck_dispatch_shift', "shift IS NULL OR shift IN ('morning','evening')")
        batch.create_check_constraint('ck_dispatch_milk_type', "milk_type IS NULL OR milk_type IN ('cow','buffalo')")
        batch.create_unique_constraint('uq_dispatch_request',['dairy_id','request_id'])
        batch.create_index('ix_dispatch_dairy_day',['dairy_id','dispatch_date'])


def downgrade():
    # Downgrading while sale charts exist would silently turn them into purchase
    # charts and discard dispatch valuation metadata. Fail rather than corrupt.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM milk_rate_charts WHERE purpose='SALE'")).scalar():
        raise RuntimeError('Cannot downgrade while sale rate charts exist; restore pre-upgrade backup instead')
    with op.batch_alter_table('milk_dispatches') as batch:
        batch.drop_index('ix_dispatch_dairy_day')
        batch.drop_constraint('uq_dispatch_request',type_='unique')
        batch.drop_constraint('ck_dispatch_milk_type',type_='check')
        batch.drop_constraint('ck_dispatch_shift',type_='check')
        batch.drop_constraint('fk_dispatch_rate_chart',type_='foreignkey')
        for field in ('version','request_fingerprint','request_id','rate_chart_id','rate_per_litre','snf','fat','milk_type','shift'):
            batch.drop_column(field)
    with op.batch_alter_table('milk_rate_charts') as batch:
        batch.drop_constraint('ck_milk_rate_chart_purpose',type_='check')
        batch.drop_column('purpose')
