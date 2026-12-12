"""evidence provenance and review

Records where each business fact came from (owner, document, search-confirmed, demonstration data), which
engine read each document, the source locator of each passage and requirement, and a person's review decision
on a requirement that has no machine rule. Also stores the solver outcome on a saved consortium plan.

Revision ID: d28047106fd5
Revises: 803609922a1f
Create Date: 2026-12-09 20:30:04.316416
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'd28047106fd5'
down_revision = '803609922a1f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'requirement_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('sme_id', sa.Integer(), nullable=False),
        sa.Column('requirement_id', sa.Integer(), nullable=False),
        sa.Column('decision', sa.String(length=20), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=True),
        sa.Column('evidence_record_id', sa.Integer(), nullable=True),
        sa.Column('note', sa.String(length=500), nullable=True),
        sa.Column('reviewed_by', sa.String(length=120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['evidence_record_id'], ['evidence_records.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['requirement_id'], ['requirements.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['sme_id'], ['smes.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('requirement_reviews', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_requirement_reviews_requirement_id'), ['requirement_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_requirement_reviews_sme_id'), ['sme_id'], unique=False)

    with op.batch_alter_table('certifications', schema=None) as batch_op:
        batch_op.add_column(sa.Column('evidence_locator', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('origin', sa.String(length=30), server_default='owner_declared', nullable=False))
        batch_op.add_column(sa.Column('confirmed_by', sa.String(length=120), nullable=True))

    with op.batch_alter_table('consortium_members', schema=None) as batch_op:
        batch_op.add_column(sa.Column('role', sa.String(length=20), server_default='partner', nullable=False))
        batch_op.add_column(sa.Column('unit_cost', sa.Float(), nullable=True))

    with op.batch_alter_table('consortium_results', schema=None) as batch_op:
        batch_op.add_column(sa.Column('solver_status', sa.String(length=20), nullable=True))

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source_kind', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('reader_engine', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('reader_model', sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column('document_structure', sa.JSON(), nullable=True))

    with op.batch_alter_table('evidence_records', schema=None) as batch_op:
        batch_op.add_column(sa.Column('chunk_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('locator', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('origin', sa.String(length=30), server_default='owner_upload', nullable=False))
        batch_op.create_foreign_key('fk_evidence_records_chunk_id', 'document_chunks', ['chunk_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('requirements', schema=None) as batch_op:
        batch_op.add_column(sa.Column('confidence_source', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('ocr_confidence', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('ocr_confidence_basis', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('source_locator', sa.JSON(), nullable=True))

    with op.batch_alter_table('sme_capabilities', schema=None) as batch_op:
        batch_op.add_column(sa.Column('evidence_locator', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('origin', sa.String(length=30), server_default='owner_declared', nullable=False))
        batch_op.add_column(sa.Column('confirmed_by', sa.String(length=120), nullable=True))

    with op.batch_alter_table('sme_indicators', schema=None) as batch_op:
        batch_op.add_column(sa.Column('evidence_locator', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('origin', sa.String(length=30), server_default='owner_declared', nullable=False))
        batch_op.add_column(sa.Column('confirmed_by', sa.String(length=120), nullable=True))

    with op.batch_alter_table('sme_machinery', schema=None) as batch_op:
        batch_op.add_column(sa.Column('origin', sa.String(length=30), server_default='owner_declared', nullable=False))
        batch_op.add_column(sa.Column('confirmed_by', sa.String(length=120), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('sme_machinery', schema=None) as batch_op:
        batch_op.drop_column('confirmed_by')
        batch_op.drop_column('origin')

    with op.batch_alter_table('sme_indicators', schema=None) as batch_op:
        batch_op.drop_column('confirmed_by')
        batch_op.drop_column('origin')
        batch_op.drop_column('evidence_locator')

    with op.batch_alter_table('sme_capabilities', schema=None) as batch_op:
        batch_op.drop_column('confirmed_by')
        batch_op.drop_column('origin')
        batch_op.drop_column('evidence_locator')

    with op.batch_alter_table('requirements', schema=None) as batch_op:
        batch_op.drop_column('source_locator')
        batch_op.drop_column('ocr_confidence_basis')
        batch_op.drop_column('ocr_confidence')
        batch_op.drop_column('confidence_source')

    with op.batch_alter_table('evidence_records', schema=None) as batch_op:
        batch_op.drop_constraint('fk_evidence_records_chunk_id', type_='foreignkey')
        batch_op.drop_column('origin')
        batch_op.drop_column('locator')
        batch_op.drop_column('chunk_id')

    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_column('document_structure')
        batch_op.drop_column('reader_model')
        batch_op.drop_column('reader_engine')
        batch_op.drop_column('source_kind')

    with op.batch_alter_table('consortium_results', schema=None) as batch_op:
        batch_op.drop_column('solver_status')

    with op.batch_alter_table('consortium_members', schema=None) as batch_op:
        batch_op.drop_column('unit_cost')
        batch_op.drop_column('role')

    with op.batch_alter_table('certifications', schema=None) as batch_op:
        batch_op.drop_column('confirmed_by')
        batch_op.drop_column('origin')
        batch_op.drop_column('evidence_locator')

    with op.batch_alter_table('requirement_reviews', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_requirement_reviews_sme_id'))
        batch_op.drop_index(batch_op.f('ix_requirement_reviews_requirement_id'))

    op.drop_table('requirement_reviews')
