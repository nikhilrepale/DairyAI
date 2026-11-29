"""Active farmer roll numbers are unique only within their collection centre.

Revision ID: c021f57a81b2
Revises: b44e91c77d2a
"""
from alembic import op
import sqlalchemy as sa

revision = 'c021f57a81b2'
down_revision = 'b44e91c77d2a'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('customers', sa.Column('center_id', sa.Integer(), nullable=True))
    op.execute('''UPDATE customers AS c SET center_id = cf.center_id
                  FROM center_farmers AS cf
                  WHERE cf.farmer_id = c.id AND cf.dairy_id = c.dairy_id''')
    op.create_foreign_key('fk_customers_center', 'customers', 'dairy_centers',
                          ['center_id'], ['id'])
    op.drop_constraint('uq_customer_dairy_code', 'customers', type_='unique')
    op.create_index('uq_active_customer_center_roll', 'customers',
                    ['dairy_id', 'center_id', 'code'], unique=True,
                    postgresql_where=sa.text('active IS TRUE AND center_id IS NOT NULL'))
    # A few older farmers have not yet been assigned to a centre. Keep those
    # legacy rows distinct until the owner assigns them to a real centre.
    op.create_index('uq_active_customer_unassigned_roll', 'customers',
                    ['dairy_id', 'code'], unique=True,
                    postgresql_where=sa.text('active IS TRUE AND center_id IS NULL'))


def downgrade():
    raise RuntimeError('Centre-level duplicate rolls may now exist. Back up and resolve duplicates before downgrading.')
