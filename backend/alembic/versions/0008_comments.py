"""Comments on selected text, and the edits the model proposed for them.

Revision ID: 0008_comments
Revises: 0007_cited_quote
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import groundscribe.db


# revision identifiers, used by Alembic.
revision: str = '0008_comments'
down_revision: Union[str, Sequence[str], None] = '0007_cited_quote'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('comments',
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'proposed', 'applied', name='commentstatus', native_enum=False, length=32), nullable=False),
    sa.Column('error', sa.String(), nullable=True),
    sa.Column('detached_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('updated_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_comments_project_id_projects', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('project_id', 'id')
    )
    op.create_table('edit_proposals',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.Column('job_id', sa.String(), nullable=False),
    sa.Column('in_scope', sa.Boolean(), nullable=False),
    sa.Column('target', sa.JSON(), nullable=False),
    sa.Column('original', sa.Text(), nullable=False),
    sa.Column('replacement', sa.Text(), nullable=False),
    sa.Column('note', sa.String(), nullable=True),
    sa.Column('unverified_figures', sa.JSON(), nullable=False),
    sa.Column('revision_ordinal', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'accepted', 'rejected', 'stale', name='proposalstatus', native_enum=False, length=32), nullable=False),
    sa.Column('created_at', groundscribe.db.UTCDateTime(), nullable=False),
    sa.Column('decided_at', groundscribe.db.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_edit_proposals_project_id_projects', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('edit_proposals', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_edit_proposals_job_id'), ['job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_edit_proposals_project_id'), ['project_id'], unique=False)

    op.create_table('edit_proposal_comments',
    sa.Column('proposal_id', sa.String(), nullable=False),
    sa.Column('comment_id', sa.String(), nullable=False),
    sa.Column('project_id', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['project_id', 'comment_id'], ['comments.project_id', 'comments.id'], name='fk_edit_proposal_comments_comments', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['proposal_id'], ['edit_proposals.id'], name='fk_edit_proposal_comments_proposal_id_edit_proposals', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('proposal_id', 'comment_id')
    )
    with op.batch_alter_table('edit_proposal_comments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_edit_proposal_comments_project_id'), ['project_id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('edit_proposal_comments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_edit_proposal_comments_project_id'))

    op.drop_table('edit_proposal_comments')
    with op.batch_alter_table('edit_proposals', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_edit_proposals_project_id'))
        batch_op.drop_index(batch_op.f('ix_edit_proposals_job_id'))

    op.drop_table('edit_proposals')
    op.drop_table('comments')
