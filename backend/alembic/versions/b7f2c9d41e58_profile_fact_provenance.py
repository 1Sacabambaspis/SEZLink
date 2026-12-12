"""profile fact provenance

Records, for each business profile value that the owner confirmed from an uploaded file (monthly capacity, staff
count, location, registration number, year established), which file it came from, where in that file, and who
confirmed it.

Revision ID: b7f2c9d41e58
Revises: d28047106fd5
Create Date: 2026-12-10 21:40:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'b7f2c9d41e58'
down_revision = 'd28047106fd5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('smes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('profile_sources', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('smes', schema=None) as batch_op:
        batch_op.drop_column('profile_sources')
