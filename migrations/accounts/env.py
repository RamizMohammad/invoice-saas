"""Migrations for the accounts app:  alembic -n accounts upgrade head"""

from src.app.accounts.tables import metadata
from src.app.core.db import database_settings, run_migrations

run_migrations(metadata, database_settings("ACCOUNTS_", "accounts"))
