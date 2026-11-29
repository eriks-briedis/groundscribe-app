"""Claims: the record kept for each factual passage, the evidence linked to it and its history.

Revision ID: 0006_claims
Revises: 0005_model_connections
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0006_claims'
down_revision: Union[str, Sequence[str], None] = '0005_model_connections'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('claims',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('text', sa.String(), nullable=False),
    sa.Column('text_hash', sa.String(), nullable=False),
    sa.Column('state', sa.Enum('unchecked', 'evidence_linked', 'needs_rechecking', 'unsupported', 'contradicted', 'resolved', name='claimstate', native_enum=False, length=32), nullable=False),
    sa.Column('kind', sa.Enum('factual', 'opinion', 'interpretation', 'quotation', 'figurative', 'unknown', name='claimkind', native_enum=False, length=32), nullable=False),
    sa.Column('origin', sa.Enum('author', 'model_draft', 'model_check', name='claimorigin', native_enum=False, length=32), nullable=False),
    sa.Column('reason', sa.String(), nullable=True),
    sa.Column('attached', sa.Boolean(), nullable=False),
    sa.Column('detached_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('pending_anchor', sa.JSON(), nullable=True),
    sa.Column('checked_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('checked_revision_ordinal', sa.Integer(), nullable=True),
    sa.Column('checked_text_hash', sa.String(), nullable=True),
    sa.Column('checked_by', sa.String(), nullable=True),
    sa.Column('checked_state', sa.Enum('unchecked', 'evidence_linked', 'unsupported', 'contradicted', name='checkoutcome', native_enum=False, length=32), nullable=True),
    sa.Column('checked_reason', sa.String(), nullable=True),
    sa.Column('resolved_reason', sa.Enum('source_wrong', 'evidence_elsewhere', 'interpretation', 'other', name='resolutionreason', native_enum=False, length=32), nullable=True),
    sa.Column('resolved_note', sa.String(), nullable=True),
    sa.Column('resolved_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('resolved_text_hash', sa.String(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_claims_project_id_projects', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_claims_project_id'), ['project_id'], unique=False)

    op.create_table('claim_evidence',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('claim_id', sa.String(), nullable=False),
    sa.Column('source_id', sa.String(), nullable=False),
    sa.Column('source_revision_ordinal', sa.Integer(), nullable=False),
    sa.Column('segment_ordinal', sa.Integer(), nullable=True),
    sa.Column('segment_text_hash', sa.String(), nullable=True),
    sa.Column('quote', sa.String(), nullable=True),
    sa.Column('note', sa.String(), nullable=True),
    sa.Column('stance', sa.Enum('supports', 'contradicts', 'cited', name='evidencestance', native_enum=False, length=32), nullable=False),
    sa.Column('attached_by', sa.Enum('author', 'model', name='evidenceattacher', native_enum=False, length=32), nullable=False),
    sa.Column('stale', sa.Boolean(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], name='fk_claim_evidence_claim_id_claims', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name='fk_claim_evidence_source_id_sources', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('claim_evidence', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_claim_evidence_claim_id'), ['claim_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_claim_evidence_source_id'), ['source_id'], unique=False)

    op.create_table('claim_events',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('claim_id', sa.String(), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('created', 'edited', 'checked', 'evidence_attached', 'evidence_removed', 'source_changed', 'resolved', 'reopened', 'detached', 'reattached', name='eventkind', native_enum=False, length=32), nullable=False),
    sa.Column('revision_ordinal', sa.Integer(), nullable=True),
    sa.Column('actor', sa.Enum('author', 'model', 'system', name='eventactor', native_enum=False, length=32), nullable=False),
    sa.Column('summary', sa.String(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], name='fk_claim_events_claim_id_claims', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('claim_id', 'sequence', name='uq_claim_events_claim_sequence')
    )
    with op.batch_alter_table('claim_events', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_claim_events_claim_id'), ['claim_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('claim_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_claim_events_claim_id'))

    op.drop_table('claim_events')
    with op.batch_alter_table('claim_evidence', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_claim_evidence_source_id'))
        batch_op.drop_index(batch_op.f('ix_claim_evidence_claim_id'))

    op.drop_table('claim_evidence')
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_claims_project_id'))

    op.drop_table('claims')
