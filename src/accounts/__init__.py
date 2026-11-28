"""
The accounts app: people, not documents.

It owns signup, login, sessions and the members of each account with their
roles. It runs as its own process (`uvicorn src.accounts.main:app`) with its
own database, and never imports the extraction service's code. Later steps
add document ownership, customer API keys and usage limits here, calling the
extraction service over HTTP.
"""
