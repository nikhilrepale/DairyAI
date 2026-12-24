"""Add isolated business-rule configuration and accounts; no legacy data rewrite."""
from alembic import op
import sqlalchemy as sa

revision = "a48800000001"
down_revision = "a48700000001"
branch_labels = None
depends_on = None

def upgrade():
    # Additive schema only.
    op.create_table('dairy_rule_versions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('rule_key', sa.String(length=36), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('definition', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column('approved_by', sa.Integer(), nullable=True),
    sa.CheckConstraint("status IN ('DRAFT','ACTIVE','DISCARDED')", name='ck_dairy_rule_status'),
    sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'rule_key', 'revision', name='uq_dairy_rule_revision')
    )
    op.create_index('ix_dairy_rule_effective', 'dairy_rule_versions', ['dairy_id', 'status', 'effective_from'], unique=False)
    op.create_table('dairy_rule_groups',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'name', name='uq_dairy_rule_group')
    )
    op.create_index(op.f('ix_dairy_rule_groups_dairy_id'), 'dairy_rule_groups', ['dairy_id'], unique=False)
    op.create_table('dairy_rule_assignments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('farmer_id', sa.Integer(), nullable=False),
    sa.Column('group_id', sa.Integer(), nullable=True),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.ForeignKeyConstraint(['farmer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['group_id'], ['dairy_rule_groups.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'farmer_id', 'effective_from', name='uq_dairy_rule_assignment')
    )
    op.create_index('ix_dairy_rule_assignment_lookup', 'dairy_rule_assignments', ['dairy_id', 'farmer_id', 'effective_from'], unique=False)
    op.create_table('dairy_rule_overrides',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('farmer_id', sa.Integer(), nullable=False),
    sa.Column('rule_key', sa.String(length=36), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.ForeignKeyConstraint(['farmer_id'], ['customers.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'farmer_id', 'rule_key', 'effective_from', name='uq_dairy_rule_override')
    )
    op.create_index('ix_dairy_rule_override_lookup', 'dairy_rule_overrides', ['dairy_id', 'farmer_id', 'effective_from'], unique=False)
    op.create_table('dairy_rule_account_events',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('farmer_id', sa.Integer(), nullable=False),
    sa.Column('rule_key', sa.String(length=36), nullable=False),
    sa.Column('bill_id', sa.Integer(), nullable=True),
    sa.Column('event_date', sa.Date(), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('reference', sa.String(length=90), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_dairy_rule_account_amount'),
    sa.ForeignKeyConstraint(['bill_id'], ['customer_bills.id'], ),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.ForeignKeyConstraint(['farmer_id'], ['customers.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'reference', name='uq_dairy_rule_account_ref')
    )
    op.create_index('ix_dairy_rule_account_lookup', 'dairy_rule_account_events', ['dairy_id', 'farmer_id', 'rule_key', 'event_date'], unique=False)
    op.create_table('dairy_rule_releases',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('farmer_id', sa.Integer(), nullable=False),
    sa.Column('rule_key', sa.String(length=36), nullable=False),
    sa.Column('term_start', sa.Date(), nullable=False),
    sa.Column('term_end', sa.Date(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('posted_bill_id', sa.Integer(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.CheckConstraint('amount >= 0 AND term_end >= term_start', name='ck_dairy_rule_release'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.ForeignKeyConstraint(['farmer_id'], ['customers.id'], ),
    sa.ForeignKeyConstraint(['posted_bill_id'], ['customer_bills.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dairy_id', 'farmer_id', 'rule_key', 'term_start', 'term_end', name='uq_dairy_rule_release')
    )
    op.create_table('dairy_rule_access',
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('support_until', sa.Date(), nullable=True),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.PrimaryKeyConstraint('dairy_id')
    )
    op.create_table('dairy_rule_presentations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dairy_id', sa.Integer(), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['dairy_id'], ['dairies.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_dairy_rule_presentation_date', 'dairy_rule_presentations', ['dairy_id', 'effective_from'], unique=False)
    # End additive schema.

def downgrade():
    op.drop_table("dairy_rule_presentations")
    op.drop_table("dairy_rule_access")
    op.drop_table("dairy_rule_releases")
    op.drop_table("dairy_rule_account_events")
    op.drop_table("dairy_rule_overrides")
    op.drop_table("dairy_rule_assignments")
    op.drop_table("dairy_rule_groups")
    op.drop_table("dairy_rule_versions")
