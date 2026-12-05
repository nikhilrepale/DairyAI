"""Allow independent owner, collector and farmer accounts on one phone."""
from alembic import op
import sqlalchemy as sa

revision = 'a38900000001'
down_revision = 'f1d376a2c90e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('account_kind', sa.String(20), nullable=False, server_default='OWNER'))
    # Existing IDs, credentials, memberships and financial links are preserved.
    op.execute("UPDATE users SET account_kind = 'FARMER' WHERE EXISTS (SELECT 1 FROM dairy_memberships m WHERE m.user_id = users.id AND m.role = 'FARMER') AND NOT EXISTS (SELECT 1 FROM dairy_memberships m WHERE m.user_id = users.id AND m.role <> 'FARMER')")
    op.execute("UPDATE users SET account_kind = 'COLLECTOR' WHERE EXISTS (SELECT 1 FROM dairy_memberships m WHERE m.user_id = users.id AND m.role = 'COLLECTOR') AND NOT EXISTS (SELECT 1 FROM dairy_memberships m WHERE m.user_id = users.id AND m.role <> 'COLLECTOR')")
    with op.batch_alter_table('users') as batch:
        batch.drop_constraint('uq_users_phone', type_='unique')
        batch.create_unique_constraint('uq_users_phone_kind', ['phone', 'account_kind'])


def downgrade():
    # Never discard accounts to force the old uniqueness rule.
    conn = op.get_bind()
    if conn.execute(sa.text('SELECT phone FROM users WHERE phone IS NOT NULL GROUP BY phone HAVING COUNT(*) > 1')).first():
        raise RuntimeError('Cannot downgrade while multiple role accounts share a phone')
    with op.batch_alter_table('users') as batch:
        batch.drop_constraint('uq_users_phone_kind', type_='unique')
        batch.create_unique_constraint('uq_users_phone', ['phone'])
        batch.drop_column('account_kind')
