"""Rounds of the editorial review, and the weight of a note.

A project keeps its latest reviews instead of the newest one only, each with its round, and a
note says whether publication should wait for it. A review that exists is the first round, and
a note that exists is one the article can be published without: nobody weighed it.

Revision ID: 0013_review_rounds
Revises: 0012_operation_job
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013_review_rounds"
down_revision: str | Sequence[str] | None = "0012_operation_job"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("reviews", schema=None) as batch_op:
        batch_op.add_column(sa.Column("round", sa.Integer(), server_default="1", nullable=False))
    with op.batch_alter_table("review_notes", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "weight",
                sa.Enum("must", "could", name="noteweight", native_enum=False, length=32),
                server_default="could",
                nullable=False,
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    # Only the latest review is kept without rounds: the earlier ones go.
    op.execute(
        "DELETE FROM review_notes WHERE review_id IN (SELECT id FROM reviews AS older WHERE "
        "older.round < (SELECT max(newer.round) FROM reviews AS newer "
        "WHERE newer.project_id = older.project_id))"
    )
    op.execute(
        "DELETE FROM reviews WHERE round < (SELECT max(newer.round) FROM reviews AS newer "
        "WHERE newer.project_id = reviews.project_id)"
    )
    with op.batch_alter_table("review_notes", schema=None) as batch_op:
        batch_op.drop_column("weight")
    with op.batch_alter_table("reviews", schema=None) as batch_op:
        batch_op.drop_column("round")
