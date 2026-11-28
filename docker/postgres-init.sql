-- Runs once, when the Postgres volume is first created. The extraction
-- database comes from POSTGRES_DB; the accounts app gets its own.
CREATE DATABASE accounts;
