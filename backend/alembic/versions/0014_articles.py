"""Several articles in a project: the article becomes a row of its own.

Until now a project was its article: its revisions, claims, comments, edit proposals, reviews and
review notes hung from the project, and the project row held the article's current revision, the
hash of its document and the line for the editor. Now the project holds the sources and the
articles, and everything that describes one article hangs from it. Jobs and operations keep
their project and gain the article, when the work was an article's.

Each project becomes exactly one article, which takes over the project's rows and its title, and
the project keeps its title as its own name, and with it whether the writer chose that name
(``title_is_custom``): the article starts with the same title and the same flag, and the
project's name follows its oldest article until the writer renames it, as it followed the
document's title. The article is given the id of its project, so no
row that named the project needs another value: the column that held the project's id now holds
the article's, and only the table it points at changes. Nothing else changes, and no row is lost.

The old code made a project with its first revision in one transaction, so every project that
exists has a head revision and gets its article. A project with none is one that a downgrade
made from a project with no article, and has no row that names it. Should rows name a project
that gets no article, the upgrade refuses, as it does for any row that points at nothing, and
leaves the database as it was.

Downgrading is possible while every project has at most one article, and refuses otherwise
rather than choose which to drop. The work of an article that was deleted goes back to
belonging to no project, as the work of a deleted project did, so that a later upgrade does not
give it to an article it was never about.

Revision ID: 0014_articles
Revises: 0013_review_rounds
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import groundscribe.db

# revision identifiers, used by Alembic.
revision: str = "0014_articles"
down_revision: str | Sequence[str] | None = "0013_review_rounds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: What a job or an operation of these kinds is about is one article.
_ARTICLE_WORK = "('check_claims', 'draft_article', 'propose_edits', 'revise_article', 'review_article')"

#: The tables that hung from the project and now hang from the article, each with the index its
#: foreign key has on the column. ``revisions`` has the unique constraint instead.
_INDEXED = ("claims", "edit_proposals", "reviews", "review_notes")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "articles",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("title_is_custom", sa.Boolean(), nullable=False),
        sa.Column("created_at", groundscribe.db.UTCDateTime(), nullable=False),
        sa.Column("updated_at", groundscribe.db.UTCDateTime(), nullable=False),
        sa.Column("head_revision_id", sa.String(), nullable=True),
        sa.Column("document_etag", sa.String(), nullable=False),
        sa.Column("review_brief", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_articles_project_id_projects", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("articles", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_articles_project_id"), ["project_id"], unique=False)

    # A project that was its article is now a project and an article of the same id. One with no
    # revision is a project that a downgrade made from a project with no article, and stays one.
    op.execute(
        "INSERT INTO articles (id, project_id, title, title_is_custom, created_at, updated_at, "
        "head_revision_id, document_etag, review_brief) "
        "SELECT id, id, title, title_is_custom, created_at, updated_at, head_revision_id, "
        "document_etag, review_brief FROM projects WHERE head_revision_id IS NOT NULL"
    )
    with op.batch_alter_table("articles", schema=None) as batch_op:
        # The two tables reference each other, so this one comes last.
        batch_op.create_foreign_key(
            "fk_articles_head_revision_id_revisions", "revisions", ["head_revision_id"], ["id"]
        )

    # SQLite rebuilds a table to change a constraint or a column's name, and cannot do the one
    # to a column that something else in the same rebuild names under its new name: so each
    # table is rebuilt to let go of the project, and again to hold the article.
    with op.batch_alter_table("revisions", schema=None) as batch_op:
        batch_op.drop_constraint("fk_revisions_project_id_projects", type_="foreignkey")
        batch_op.drop_constraint("uq_revisions_project_ordinal", type_="unique")
        batch_op.alter_column("project_id", new_column_name="article_id")
    with op.batch_alter_table("revisions", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_revisions_article_id_articles", "articles", ["article_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.create_unique_constraint("uq_revisions_article_ordinal", ["article_id", "ordinal"])

    for table in _INDEXED:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_constraint(f"fk_{table}_project_id_projects", type_="foreignkey")
            batch_op.drop_index(f"ix_{table}_project_id")
            batch_op.alter_column("project_id", new_column_name="article_id")
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.create_foreign_key(
                f"fk_{table}_article_id_articles", "articles", ["article_id"], ["id"], ondelete="CASCADE"
            )
            batch_op.create_index(f"ix_{table}_article_id", ["article_id"], unique=False)

    # The answers of a comment point at the comment by its article and its id.
    with op.batch_alter_table("edit_proposal_comments", schema=None) as batch_op:
        batch_op.drop_constraint("fk_edit_proposal_comments_comments", type_="foreignkey")
        batch_op.drop_index("ix_edit_proposal_comments_project_id")
        batch_op.alter_column("project_id", new_column_name="article_id")
    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.drop_constraint("fk_comments_project_id_projects", type_="foreignkey")
        batch_op.alter_column("project_id", new_column_name="article_id")
    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_comments_article_id_articles", "articles", ["article_id"], ["id"], ondelete="CASCADE"
        )
    with op.batch_alter_table("edit_proposal_comments", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_edit_proposal_comments_comments",
            "comments",
            ["article_id", "comment_id"],
            ["article_id", "id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_edit_proposal_comments_article_id", ["article_id"], unique=False)

    for table in ("jobs", "operations"):
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column("article_id", sa.String(), nullable=True))
            batch_op.create_foreign_key(
                f"fk_{table}_article_id_articles", "articles", ["article_id"], ["id"], ondelete="SET NULL"
            )
            batch_op.create_index(f"ix_{table}_article_id", ["article_id"], unique=False)
        op.execute(
            f"UPDATE {table} SET article_id = project_id "
            f"WHERE project_id IN (SELECT id FROM articles) AND kind IN {_ARTICLE_WORK}"
        )

    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_constraint("fk_projects_head_revision_id_revisions", type_="foreignkey")
        batch_op.drop_column("head_revision_id")
        batch_op.drop_column("document_etag")
        batch_op.drop_column("review_brief")


def downgrade() -> None:
    """Downgrade schema."""
    crowded = op.get_bind().execute(
        sa.text(
            "SELECT projects.title, count(articles.id) FROM projects "
            "JOIN articles ON articles.project_id = projects.id "
            "GROUP BY projects.id, projects.title HAVING count(articles.id) > 1 "
            "ORDER BY projects.title"
        )
    ).all()
    if crowded:
        named = "; ".join(f"{title!r} ({count} articles)" for title, count in crowded)
        raise RuntimeError(
            "This database cannot go back to a version where a project is one article. "
            f"Projects with several articles: {named}. Delete the articles you do not want to "
            "keep, or the project, and downgrade again."
        )

    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(sa.Column("head_revision_id", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("document_etag", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("review_brief", sa.String(length=500), nullable=True))
    # A project becomes its one article again, and keeps its own name. One with no article is a
    # project with no revision, which a later upgrade makes a project with no article again.
    for column in ("head_revision_id", "document_etag", "review_brief"):
        op.execute(
            f"UPDATE projects SET {column} = (SELECT articles.{column} FROM articles "
            "WHERE articles.project_id = projects.id) "
            "WHERE EXISTS (SELECT 1 FROM articles WHERE articles.project_id = projects.id)"
        )
    op.execute("UPDATE projects SET document_etag = '' WHERE document_etag IS NULL")
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.alter_column("document_etag", existing_type=sa.String(), nullable=False)
        batch_op.create_foreign_key(
            "fk_projects_head_revision_id_revisions", "revisions", ["head_revision_id"], ["id"]
        )

    # The work of a deleted article names a project and no article; it is let go of the project
    # as it was when the project was deleted. What named an article now names its project, and
    # the keys that told one article's work from another's name the project too.
    for table in ("operations", "jobs"):
        op.execute(
            f"UPDATE {table} SET project_id = NULL "
            f"WHERE article_id IS NULL AND kind IN {_ARTICLE_WORK}"
        )
    op.execute(
        "UPDATE jobs SET dedupe_key = REPLACE(dedupe_key, article_id, project_id), "
        "active_key = REPLACE(active_key, article_id, project_id) "
        "WHERE article_id IS NOT NULL AND article_id <> project_id"
    )
    for table in ("operations", "jobs"):
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_index(f"ix_{table}_article_id")
            batch_op.drop_constraint(f"fk_{table}_article_id_articles", type_="foreignkey")
            batch_op.drop_column("article_id")

    # Each row that named its article names its project again: that article's.
    with op.batch_alter_table("edit_proposal_comments", schema=None) as batch_op:
        batch_op.drop_constraint("fk_edit_proposal_comments_comments", type_="foreignkey")
        batch_op.drop_index("ix_edit_proposal_comments_article_id")
        batch_op.alter_column("article_id", new_column_name="project_id")
    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.drop_constraint("fk_comments_article_id_articles", type_="foreignkey")
        batch_op.alter_column("article_id", new_column_name="project_id")
    with op.batch_alter_table("revisions", schema=None) as batch_op:
        batch_op.drop_constraint("fk_revisions_article_id_articles", type_="foreignkey")
        batch_op.drop_constraint("uq_revisions_article_ordinal", type_="unique")
        batch_op.alter_column("article_id", new_column_name="project_id")
    for table in _INDEXED:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_constraint(f"fk_{table}_article_id_articles", type_="foreignkey")
            batch_op.drop_index(f"ix_{table}_article_id")
            batch_op.alter_column("article_id", new_column_name="project_id")

    for table in ("revisions", "comments", "edit_proposal_comments", *_INDEXED):
        op.execute(
            f"UPDATE {table} SET project_id = (SELECT articles.project_id FROM articles "
            f"WHERE articles.id = {table}.project_id)"
        )

    with op.batch_alter_table("revisions", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_revisions_project_id_projects", "projects", ["project_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.create_unique_constraint("uq_revisions_project_ordinal", ["project_id", "ordinal"])
    for table in _INDEXED:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.create_foreign_key(
                f"fk_{table}_project_id_projects", "projects", ["project_id"], ["id"], ondelete="CASCADE"
            )
            batch_op.create_index(f"ix_{table}_project_id", ["project_id"], unique=False)
    with op.batch_alter_table("comments", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_comments_project_id_projects", "projects", ["project_id"], ["id"], ondelete="CASCADE"
        )
    with op.batch_alter_table("edit_proposal_comments", schema=None) as batch_op:
        batch_op.create_foreign_key(
            "fk_edit_proposal_comments_comments",
            "comments",
            ["project_id", "comment_id"],
            ["project_id", "id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_edit_proposal_comments_project_id", ["project_id"], unique=False)

    op.drop_table("articles")
