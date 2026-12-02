"""Migrations for the extraction service:  alembic -n extraction upgrade head"""

from src.app.core.db import database_settings, run_migrations
from src.app.documents.tables import metadata

run_migrations(metadata, database_settings("", "extraction"))
