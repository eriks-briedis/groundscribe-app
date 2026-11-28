"""Projects and their revisions; the project of a job or operation becomes a foreign key.

Revision ID: 0003_projects
Revises: 0002_accounts
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0003_projects'
down_revision: Union[str, Sequence[str], None] = '0002_accounts'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('projects',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('title', sa.String(), nullable=False),
    sa.Column('title_is_custom', sa.Boolean(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('last_opened_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('head_revision_id', sa.String(), nullable=True),
    sa.Column('document_etag', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_projects_user_id_users'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_projects_user_id'), ['user_id'], unique=False)

    op.create_table('revisions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('snapshot_id', sa.String(), nullable=False),
    sa.Column('kind', sa.Enum('created', 'autosave', 'saved', 'restored', 'model_draft', 'model_edit', name='revisionkind', native_enum=False, length=32), nullable=False),
    sa.Column('name', sa.String(), nullable=True),
    sa.Column('summary', sa.String(), nullable=True),
    sa.Column('word_count', sa.Integer(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('restored_from_ordinal', sa.Integer(), nullable=True),
    sa.Column('operation_id', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['operation_id'], ['operations.id'], name='fk_revisions_operation_id_operations'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_revisions_project_id_projects', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['snapshot_id'], ['artifact_snapshots.id'], name='fk_revisions_snapshot_id_artifact_snapshots'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'ordinal', name='uq_revisions_project_ordinal')
    )

    # Projects and revisions reference each other, so this one comes last.
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_projects_head_revision_id_revisions', 'revisions', ['head_revision_id'], ['id'])

    # No project existed before this revision, so a project recorded until now
    # names nothing and could not satisfy the new foreign keys.
    op.execute("UPDATE jobs SET project_id = NULL")
    op.execute("UPDATE operations SET project_id = NULL")

    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_jobs_project_id_projects', 'projects', ['project_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.create_foreign_key('fk_operations_project_id_projects', 'projects', ['project_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.drop_constraint('fk_operations_project_id_projects', type_='foreignkey')

    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_constraint('fk_jobs_project_id_projects', type_='foreignkey')

    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_constraint('fk_projects_head_revision_id_revisions', type_='foreignkey')

    op.drop_table('revisions')
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_projects_user_id'))

    op.drop_table('projects')
