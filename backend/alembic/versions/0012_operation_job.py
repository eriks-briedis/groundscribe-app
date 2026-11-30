"""The background job an operation was run for, so that the model calls of a job can be found.

Revision ID: 0012_operation_job
Revises: 0011_editorial_review
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0012_operation_job'
down_revision: Union[str, Sequence[str], None] = '0011_editorial_review'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('job_id', sa.String(), nullable=True))
        batch_op.create_index(batch_op.f('ix_operations_job_id'), ['job_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('operations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_operations_job_id'))
        batch_op.drop_column('job_id')
