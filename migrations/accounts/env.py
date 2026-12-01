"""Migrations for the accounts app:  alembic -n accounts upgrade head"""

from src.accounts.repositories.tables import metadata
from src.db.migrations import database_settings, run_migrations

run_migrations(metadata, database_settings("ACCOUNTS_", "accounts"))
