"""Claim evidence: keep the writer's own quote while a check shows the one it verified.

Revision ID: 0007_cited_quote
Revises: 0006_claims
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0007_cited_quote'
down_revision: Union[str, Sequence[str], None] = '0006_claims'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('claim_evidence', schema=None) as batch_op:
        batch_op.add_column(sa.Column('author_quote', sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('claim_evidence', schema=None) as batch_op:
        batch_op.drop_column('author_quote')
