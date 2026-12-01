"""Migrations for the extraction service:  alembic -n extraction upgrade head"""

from src.db.migrations import database_settings, run_migrations
from src.db_tables import metadata

run_migrations(metadata, database_settings("", "extraction"))
