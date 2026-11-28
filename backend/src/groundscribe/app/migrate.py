"""Bringing the configured database up to the current schema.

The Alembic configuration is built in code rather than read from
``alembic.ini``: that file sits at the root of a checkout, and an installed
package has no checkout. ``alembic.ini`` remains for the ``alembic`` command a
developer uses to write a new revision.
"""

from __future__ import annotations

from alembic import command
from alembic.config import Config

from groundscribe.paths import migrations_root


def migration_config() -> Config:
    """An Alembic configuration pointing at the migrations shipped with this code."""
    config = Config()
    config.set_main_option("script_location", str(migrations_root()))
    return config


def upgrade_database() -> None:
    """Migrate the database the application uses to the latest schema."""
    command.upgrade(migration_config(), "head")


__all__ = ["migration_config", "upgrade_database"]
