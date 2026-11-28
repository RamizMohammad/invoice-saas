from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, insert, select, update

from src.accounts.repositories.tables import refresh_tokens
from src.common.db.repository import Document, Repository, new_id, utcnow

_c = refresh_tokens.c


class RefreshTokenRepository(Repository):
    async def create(self, *, user_id: str, token_hash: str, expires_at: datetime) -> Document:
        # Expired tokens of this user are no use to anyone; clear them as we go.
        await self._run(delete(refresh_tokens).where(_c.user_id == user_id, _c.expires_at <= utcnow()))
        values = {
            "id": new_id("rft"),
            "user_id": user_id,
            "token_hash": token_hash,
            "expires_at": expires_at,
            "created_at": utcnow(),
        }
        return await self._insert(insert(refresh_tokens).values(**values).returning(refresh_tokens))

    async def find_by_hash(self, token_hash: str) -> Document | None:
        return await self._one(select(refresh_tokens).where(_c.token_hash == token_hash))

    async def revoke(self, token_id: str, *, replaced_by: str | None = None) -> Document | None:
        """Revoke one token. Returns None when it was already revoked (lost a race)."""
        return await self._one(
            update(refresh_tokens)
            .where(_c.id == token_id, _c.revoked_at.is_(None))
            .values(revoked_at=utcnow(), replaced_by=replaced_by)
            .returning(refresh_tokens)
        )

    async def revoke_all_for_user(self, user_id: str) -> int:
        return await self._run(
            update(refresh_tokens).where(_c.user_id == user_id, _c.revoked_at.is_(None)).values(revoked_at=utcnow())
        )
