"""Migrations for the extraction service:  alembic -n extraction upgrade head"""

from src.app.all_tables import metadata
from src.app.db import database_settings, run_migrations

run_migrations(metadata, database_settings("", "extraction"))
