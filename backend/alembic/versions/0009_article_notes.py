"""Notes on the whole article: a comment gains the scope it is about.

Revision ID: 0009_article_notes
Revises: 0008_comments
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009_article_notes"
down_revision: str | Sequence[str] | None = "0008_comments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("comments", schema=None) as batch_op:
        # Every comment that exists is about a passage, and the default says so.
        batch_op.add_column(
            sa.Column(
                "scope",
                sa.Enum("selection", "article", name="commentscope", native_enum=False, length=32),
                server_default="selection",
                nullable=False,
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    # A note on the whole article has no mark, so as a comment on a passage it would be
    # detached by the next save. It goes with the column that says what it is.
    op.execute("DELETE FROM comments WHERE scope = 'article'")
    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.drop_column("scope")
