"""
API key format, generation and hashing.

A key looks like `ep_<prefix>_<secret>`:
    prefix  12 lowercase chars, stored in clear, shown in listings, used for lookup
    secret  40 random chars, never stored

Only HMAC-SHA256(pepper, full key) is stored. The pepper lives in settings,
not the database, so a database dump alone cannot be used to verify guesses.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import string
from dataclasses import dataclass

KEY_PREFIX = "ep"
_PREFIX_ALPHABET = string.ascii_lowercase + string.digits
_PREFIX_LENGTH = 12
_KEY_PATTERN = re.compile(rf"^{KEY_PREFIX}_([a-z0-9]{{{_PREFIX_LENGTH}}})_([A-Za-z0-9_\-]{{40,}})$")


@dataclass(frozen=True)
class GeneratedApiKey:
    key: str  # shown to the user exactly once
    prefix: str


def generate_api_key() -> GeneratedApiKey:
    prefix = "".join(secrets.choice(_PREFIX_ALPHABET) for _ in range(_PREFIX_LENGTH))
    secret = secrets.token_urlsafe(30)  # 40 characters
    return GeneratedApiKey(key=f"{KEY_PREFIX}_{prefix}_{secret}", prefix=prefix)


def parse_prefix(key: str) -> str | None:
    """Return the lookup prefix, or None when the string is not a well-formed key."""
    match = _KEY_PATTERN.match(key)
    return match.group(1) if match else None


def hash_api_key(key: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), key.encode(), hashlib.sha256).hexdigest()


def verify_api_key(key: str, stored_hash: str, pepper: str) -> bool:
    return hmac.compare_digest(hash_api_key(key, pepper), stored_hash)
