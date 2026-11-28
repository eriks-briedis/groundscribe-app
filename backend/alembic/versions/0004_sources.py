"""Sources: files and pasted text for an article, their revisions and located text segments.

Revision ID: 0004_sources
Revises: 0003_projects
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0004_sources'
down_revision: Union[str, Sequence[str], None] = '0003_projects'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('sources',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('media_type', sa.String(), nullable=False),
    sa.Column('role', sa.Enum('source', 'draft', name='sourcerole', native_enum=False, length=32), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('current_revision_id', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_sources_project_id_projects', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sources_project_id'), ['project_id'], unique=False)

    op.create_table('source_revisions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('source_id', sa.String(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(), nullable=False),
    sa.Column('original_snapshot_id', sa.String(), nullable=False),
    sa.Column('text_snapshot_id', sa.String(), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('content_hash', sa.String(), nullable=False),
    sa.Column('status', sa.Enum('processing', 'ready', 'unreadable', 'failed', name='revisionstatus', native_enum=False, length=32), nullable=False),
    sa.Column('status_detail', sa.String(), nullable=True),
    sa.Column('locator_kind', sa.Enum('line', 'page', 'paragraph', 'row', 'none', name='locatorkind', native_enum=False, length=32), nullable=False),
    sa.Column('segment_count', sa.Integer(), nullable=False),
    sa.Column('char_count', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.String(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('extracted_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['original_snapshot_id'], ['artifact_snapshots.id'], name='fk_source_revisions_original_snapshot_id_artifact_snapshots'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name='fk_source_revisions_source_id_sources', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['text_snapshot_id'], ['artifact_snapshots.id'], name='fk_source_revisions_text_snapshot_id_artifact_snapshots'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_id', 'ordinal', name='uq_source_revisions_source_ordinal')
    )

    # Sources and their revisions reference each other, so this one comes last.
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_sources_current_revision_id_source_revisions', 'source_revisions', ['current_revision_id'], ['id'])

    op.create_table('source_segments',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('revision_id', sa.String(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('heading', 'paragraph', 'list', 'code', 'quote', 'row', name='segmentkind', native_enum=False, length=32), nullable=False),
    sa.Column('text', sa.String(), nullable=False),
    sa.Column('text_hash', sa.String(), nullable=False),
    sa.Column('char_start', sa.Integer(), nullable=False),
    sa.Column('char_end', sa.Integer(), nullable=False),
    sa.Column('locator', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['revision_id'], ['source_revisions.id'], name='fk_source_segments_revision_id_source_revisions', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('revision_id', 'ordinal', name='uq_source_segments_revision_ordinal')
    )
    with op.batch_alter_table('source_segments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_source_segments_revision_id'), ['revision_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('source_segments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_source_segments_revision_id'))

    op.drop_table('source_segments')
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.drop_constraint('fk_sources_current_revision_id_source_revisions', type_='foreignkey')

    op.drop_table('source_revisions')
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sources_project_id'))

    op.drop_table('sources')
