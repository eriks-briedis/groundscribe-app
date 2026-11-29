"""Access keys, the batches a program imports, and where a source came from.

Revision ID: 0010_mcp_import
Revises: 0009_article_notes
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0010_mcp_import'
down_revision: Union[str, Sequence[str], None] = '0009_article_notes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('access_keys',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('prefix', sa.String(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('last_used_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_access_keys_user_id_users', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash', name='uq_access_keys_token_hash')
    )
    with op.batch_alter_table('access_keys', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_access_keys_user_id'), ['user_id'], unique=False)

    op.create_table('staged_uploads',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('file_name', sa.String(), nullable=False),
    sa.Column('snapshot_id', sa.String(), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('content_hash', sa.String(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('expires_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['snapshot_id'], ['artifact_snapshots.id'], name='fk_staged_uploads_snapshot_id_artifact_snapshots'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_staged_uploads_user_id_users', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('staged_uploads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_staged_uploads_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_staged_uploads_user_id'), ['user_id'], unique=False)

    op.create_table('staged_imports',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('items', sa.JSON(), nullable=False),
    sa.Column('staged_bytes', sa.Integer(), nullable=False),
    sa.Column('result', sa.JSON(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('expires_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('committed_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_staged_imports_project_id_projects', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_staged_imports_user_id_users', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('staged_imports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_staged_imports_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_staged_imports_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_staged_imports_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('source_revisions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('origin_revision', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('origin_author', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('origin_recorded_at', groundscribe.db.UTCDateTime(), nullable=True))

    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.add_column(sa.Column('origin', sa.String(), nullable=True))



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.drop_column('origin')

    with op.batch_alter_table('source_revisions', schema=None) as batch_op:
        batch_op.drop_column('origin_recorded_at')
        batch_op.drop_column('origin_author')
        batch_op.drop_column('origin_revision')

    with op.batch_alter_table('staged_imports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_staged_imports_user_id'))
        batch_op.drop_index(batch_op.f('ix_staged_imports_project_id'))
        batch_op.drop_index(batch_op.f('ix_staged_imports_expires_at'))

    op.drop_table('staged_imports')
    with op.batch_alter_table('staged_uploads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_staged_uploads_user_id'))
        batch_op.drop_index(batch_op.f('ix_staged_uploads_expires_at'))

    op.drop_table('staged_uploads')
    with op.batch_alter_table('access_keys', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_access_keys_user_id'))

    op.drop_table('access_keys')
    # What was staged for an import has no table to belong to any more; its snapshot rows go
    # with it (the bytes stay until `groundscribe storage prune`, like any deleted content).
    op.execute("DELETE FROM artifact_snapshots WHERE artifact_type = 'staged_import'")
