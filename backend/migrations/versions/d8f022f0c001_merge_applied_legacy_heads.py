"""Merge already-applied DairyAI legacy Alembic branches.

Revision ID: d8f022f0c001
Revises: b86d21a73232, c9130b1a711d

Both parents were already present in alembic_version. This migration
contains no DDL and must not recreate any existing tables.
"""
revision = 'd8f022f0c001'
down_revision = ('b86d21a73232', 'c9130b1a711d')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
