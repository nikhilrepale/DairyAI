"""Correct farmer bill deductions and link finalization notices to bills.

Revision ID: e3120f8b401a
Revises: a38900000001
"""
from alembic import op
import sqlalchemy as sa

revision = 'e3120f8b401a'
down_revision = 'a38900000001'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    policy_columns = {column['name'] for column in inspector.get_columns('dairy_financial_policies')}
    if 'management_deduction' not in policy_columns:
        op.add_column('dairy_financial_policies', sa.Column(
            'management_deduction', sa.Numeric(12, 2), nullable=False,
            server_default=sa.text('0')))
    with op.batch_alter_table('dairy_financial_policies') as batch:
        batch.drop_constraint('ck_dairy_financial_policy_anamat', type_='check')
        batch.create_check_constraint(
            'ck_dairy_financial_policy_anamat',
            '(anamat_cow_rate IS NULL OR anamat_cow_rate >= 0) AND '
            '(anamat_buffalo_rate IS NULL OR anamat_buffalo_rate >= 0) AND '
            'anamat_rate >= 0 AND management_deduction >= 0')

    notification_columns = {column['name'] for column in inspector.get_columns('v3_notifications')}
    if 'billing_period_id' not in notification_columns:
        with op.batch_alter_table('v3_notifications') as batch:
            batch.add_column(sa.Column('billing_period_id', sa.Integer(), nullable=True))
            batch.drop_constraint('ck_v3_notice_one_source', type_='check')
            batch.create_foreign_key('fk_v3_notifications_billing_period_id', 'billing_periods',
                                     ['billing_period_id'], ['id'])
            batch.create_index('ix_v3_notifications_billing_period_id', ['billing_period_id'])
            batch.create_check_constraint('ck_v3_notice_one_source',
                '(collection_id IS NULL OR feed_sale_id IS NULL) AND '
                '(collection_id IS NULL OR billing_period_id IS NULL) AND '
                '(feed_sale_id IS NULL OR billing_period_id IS NULL)')


def downgrade():
    inspector = sa.inspect(op.get_bind())
    notification_columns = {column['name'] for column in inspector.get_columns('v3_notifications')}
    if 'billing_period_id' in notification_columns:
        with op.batch_alter_table('v3_notifications') as batch:
            batch.drop_index('ix_v3_notifications_billing_period_id')
            batch.drop_constraint('ck_v3_notice_one_source', type_='check')
            batch.drop_constraint('fk_v3_notifications_billing_period_id', type_='foreignkey')
            batch.drop_column('billing_period_id')
            batch.create_check_constraint('ck_v3_notice_one_source',
                '(collection_id IS NULL OR feed_sale_id IS NULL)')
    with op.batch_alter_table('dairy_financial_policies') as batch:
        batch.drop_constraint('ck_dairy_financial_policy_anamat', type_='check')
        batch.create_check_constraint(
            'ck_dairy_financial_policy_anamat',
            '(anamat_cow_rate IS NULL OR anamat_cow_rate >= 0) AND '
            '(anamat_buffalo_rate IS NULL OR anamat_buffalo_rate >= 0) AND anamat_rate >= 0')
        batch.drop_column('management_deduction')
