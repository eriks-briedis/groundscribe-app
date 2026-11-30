"""The editorial review of an article: the latest review of a project, its notes, and the
writer's line for the editor.

Revision ID: 0011_editorial_review
Revises: 0010_mcp_import
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0011_editorial_review'
down_revision: Union[str, Sequence[str], None] = '0010_mcp_import'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('reviews',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('job_id', sa.String(), nullable=False),
    sa.Column('verdict', sa.Enum('ready', 'nearly_ready', 'not_ready', name='reviewverdict', native_enum=False, length=32), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('brief', sa.String(), nullable=True),
    sa.Column('revision_ordinal', sa.Integer(), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_reviews_project_id_projects', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('reviews', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_reviews_project_id'), ['project_id'], unique=False)

    op.create_table('review_notes',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('review_id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('structure', 'clarity', 'accuracy', 'style', 'missing', 'cut', name='reviewnotekind', native_enum=False, length=32), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('scope', sa.Enum('selection', 'article', name='commentscope', native_enum=False, length=32), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('target', sa.JSON(), nullable=True),
    sa.Column('status', sa.Enum('open', 'accepted', 'discarded', name='notestatus', native_enum=False, length=32), nullable=False),
    sa.Column('comment_id', sa.String(), nullable=True),
    sa.Column('decided_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_review_notes_project_id_projects', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['review_id'], ['reviews.id'], name='fk_review_notes_review_id_reviews', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('review_notes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_review_notes_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_review_notes_review_id'), ['review_id'], unique=False)

    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('review_brief', sa.String(length=500), nullable=True))



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('review_brief')

    with op.batch_alter_table('review_notes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_review_notes_review_id'))
        batch_op.drop_index(batch_op.f('ix_review_notes_project_id'))

    op.drop_table('review_notes')
    with op.batch_alter_table('reviews', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_reviews_project_id'))

    op.drop_table('reviews')
