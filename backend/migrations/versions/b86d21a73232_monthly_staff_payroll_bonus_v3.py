"""Separate staff payroll and V3 milk bonus allocation.

Revision ID: b86d21a73232
Revises: e5b31c7a2408
"""
from alembic import op
import sqlalchemy as sa
revision='b86d21a73232'
down_revision='e5b31c7a2408'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('dairy_workers',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('employee_code',sa.String(30),nullable=False),
        sa.Column('full_name',sa.String(120),nullable=False),
        sa.Column('role',sa.String(80),nullable=False),
        sa.Column('phone',sa.String(20)),
        sa.Column('farmer_id',sa.Integer(),sa.ForeignKey('customers.id')),
        sa.Column('collector_user_id',sa.Integer(),sa.ForeignKey('users.id')),
        sa.Column('monthly_salary',sa.Numeric(12,2),nullable=False),
        sa.Column('bank_details_encrypted',sa.Text()),
        sa.Column('active',sa.Boolean(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.UniqueConstraint('dairy_id','employee_code',name='uq_dairy_worker_code'),
        sa.CheckConstraint('monthly_salary >= 0',name='ck_worker_salary_nonnegative'))
    op.create_index('ix_dairy_workers_dairy_id','dairy_workers',['dairy_id'])
    op.create_table('salary_runs',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('year',sa.Integer(),nullable=False),sa.Column('month',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(12),nullable=False),sa.Column('payment_date',sa.Date()),
        sa.Column('debit_snapshot_encrypted',sa.Text()),
        sa.Column('finalized_at',sa.DateTime(timezone=True)),
        sa.Column('created_by',sa.Integer(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.UniqueConstraint('dairy_id','year','month',name='uq_salary_month'),
        sa.CheckConstraint('month BETWEEN 1 AND 12',name='ck_salary_month'),
        sa.CheckConstraint("status IN ('DRAFT','FINALIZED')",name='ck_salary_status'))
    op.create_index('ix_salary_runs_dairy_id','salary_runs',['dairy_id'])
    op.create_table('salary_lines',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('run_id',sa.Integer(),sa.ForeignKey('salary_runs.id'),nullable=False),
        sa.Column('worker_id',sa.Integer(),sa.ForeignKey('dairy_workers.id'),nullable=False),
        sa.Column('worker_name_snapshot',sa.String(120),nullable=False),
        sa.Column('worker_code_snapshot',sa.String(30),nullable=False),
        sa.Column('role_snapshot',sa.String(80),nullable=False),
        sa.Column('base_salary',sa.Numeric(12,2),nullable=False),
        sa.Column('allowance',sa.Numeric(12,2),nullable=False),
        sa.Column('deduction',sa.Numeric(12,2),nullable=False),
        sa.Column('net_salary',sa.Numeric(12,2),nullable=False),
        sa.Column('bank_snapshot_encrypted',sa.Text()),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.UniqueConstraint('run_id','worker_id',name='uq_salary_run_worker'),
        sa.CheckConstraint('net_salary >= 0 AND deduction >= 0 AND allowance >= 0',name='ck_salary_line_values'))
    op.create_index('ix_salary_lines_dairy_id','salary_lines',['dairy_id'])
    op.create_index('ix_salary_lines_run_id','salary_lines',['run_id'])
    op.create_table('milk_bonus_v3_allocations',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('dairy_id',sa.Integer(),sa.ForeignKey('dairies.id'),nullable=False),
        sa.Column('award_id',sa.Integer(),sa.ForeignKey('milk_bonus_awards.id'),nullable=False),
        sa.Column('collection_id',sa.Integer(),sa.ForeignKey('v3_milk_collections.id'),nullable=False),
        sa.Column('litres_snapshot',sa.Numeric(14,3),nullable=False),
        sa.UniqueConstraint('dairy_id','collection_id',name='uq_bonus_v3_milk_once'),
        sa.CheckConstraint('litres_snapshot > 0',name='ck_bonus_v3_litres'))
    op.create_index('ix_milk_bonus_v3_allocations_dairy_id','milk_bonus_v3_allocations',['dairy_id'])
    op.create_index('ix_milk_bonus_v3_allocations_award_id','milk_bonus_v3_allocations',['award_id'])


def downgrade():
    # Do not accidentally destroy payroll, salary slips, or already dispatched awards.
    conn=op.get_bind()
    for table in ('salary_lines','salary_runs','milk_bonus_v3_allocations','dairy_workers'):
        if conn.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first():
            raise RuntimeError('Downgrade blocked: payroll or bonus allocation records exist')
    op.drop_table('milk_bonus_v3_allocations')
    op.drop_table('salary_lines')
    op.drop_table('salary_runs')
    op.drop_table('dairy_workers')
