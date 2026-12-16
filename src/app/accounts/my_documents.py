"""
Extractions, scoped to the caller's account.

Every call checks the ownership table first. An extraction that belongs to
another account answers 404, exactly like one that does not exist, so ids
cannot be probed. Only then is the call forwarded to the extraction service.

Duplicates are per account: the same file uploaded twice in one account is
one extraction, but two accounts uploading the same file each get their own
(the extraction service is called with dedupe=false), so one account's
corrections or delete never touch another's.

Usage: every new extraction takes one document of the account's monthly
allowance (a duplicate returned from the account's own copies does not).
A failed extraction that is replaced by a fresh upload is refunded.

Who may do what: every member uploads, views, corrects and exports; owners,
admins and API keys delete.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from src.app.accounts.members import Caller, require_role
from src.app.accounts.roles import Role
from src.app.accounts.tables import OwnedExtractionRepository
from src.app.accounts.usage import UsageService
from src.app.core.db import Document, DuplicateError
from src.app.documents.client import ExtractionClient, ExtractionServiceError
from src.common.errors import BadRequestError, NotFoundError

logger = logging.getLogger(__name__)

_NOT_FOUND = "Extraction not found."
_MAX_FILENAME = 255


class ExtractionAccessService:
    def __init__(self, *, owned: OwnedExtractionRepository, client: ExtractionClient, usage: UsageService) -> None:
        self._owned = owned
        self._client = client
        self._usage = usage

    async def upload(
        self,
        caller: Caller,
        *,
        doc_type: str,
        filename: str | None,
        content_type: str,
        data: bytes,
        products: str | None = None,
    ) -> tuple[dict[str, Any], int]:
        """Returns (extraction, HTTP status): 202 when it started, 200 for this account's existing copy."""
        sha256 = hashlib.sha256(data).hexdigest()
        filename = (filename or "upload")[:_MAX_FILENAME]

        existing = await self._owned.find_by_hash(caller.account_id, doc_type, sha256)
        if existing is not None:
            current = await self._fetch_or_forget(existing)
            if current is not None and current["status"] != "failed":
                return _with_owner(current, existing), 200
            # Failed before (or gone): start again with a fresh extraction, and refund the failed one.
            await self._client.delete(existing["id"])
            await self._owned.delete(caller.account_id, existing["id"])
            await self._usage.refund(caller, existing["id"])

        slot = await self._usage.reserve(caller, doc_type)
        try:
            created, status_code = await self._client.create(
                doc_type=doc_type, filename=filename, content_type=content_type, data=data, products=products
            )
        except BaseException:
            await self._usage.release(slot)
            raise
        try:
            row = await self._owned.create(
                extraction_id=created["id"],
                account_id=caller.account_id,
                uploaded_by=caller.user_id,
                api_key_id=caller.api_key_id,
                doc_type=doc_type,
                filename=filename,
                sha256=sha256,
            )
        except DuplicateError:
            # The same file was uploaded to this account at the same moment: keep the other one.
            await self._usage.release(slot)
            await self._client.delete(created["id"])
            winner = await self._owned.find_by_hash(caller.account_id, doc_type, sha256)
            if winner is None:
                raise
            return _with_owner(await self._client.get(winner["id"]), winner), 200
        await self._usage.confirm(slot, extraction_id=created["id"], pages=created.get("file", {}).get("page_count", 0))

        logger.info("Extraction uploaded | account=%s extraction=%s", caller.account_id, created["id"])
        return _with_owner(created, row), status_code

    async def list(self, caller: Caller, *, limit: int, cursor: str | None, doc_type: str | None) -> dict[str, Any]:
        if cursor is not None and not cursor.startswith("doc_"):
            raise BadRequestError("Invalid cursor.")
        rows = await self._owned.list(caller.account_id, limit=limit + 1, before_id=cursor, doc_type=doc_type)
        page, more = rows[:limit], len(rows) > limit
        current = await self._client.get_many([row["id"] for row in page])
        # A row whose extraction is gone from the service is skipped, not shown as an error.
        items = [_with_owner(current[row["id"]], row) for row in page if row["id"] in current]
        return {"items": items, "next_cursor": page[-1]["id"] if more else None}

    async def get(self, caller: Caller, extraction_id: str) -> dict[str, Any]:
        row = await self._require(caller, extraction_id)
        return _with_owner(await self._client.get(extraction_id), row)

    async def correct(self, caller: Caller, extraction_id: str, body: dict[str, Any]) -> dict[str, Any]:
        row = await self._require(caller, extraction_id)
        return _with_owner(await self._client.correct(extraction_id, body), row)

    async def review(self, caller: Caller, extraction_id: str) -> dict[str, Any]:
        row = await self._require(caller, extraction_id)
        return _with_owner(await self._client.review(extraction_id), row)

    async def file(self, caller: Caller, extraction_id: str):
        await self._require(caller, extraction_id)
        return await self._client.file(extraction_id)

    async def export(self, caller: Caller, extraction_id: str, export_format: str):
        await self._require(caller, extraction_id)
        return await self._client.export(extraction_id, export_format)

    async def delete(self, caller: Caller, extraction_id: str) -> None:
        require_role(caller, Role.OWNER, Role.ADMIN)
        await self._require(caller, extraction_id)
        await self._client.delete(extraction_id)
        await self._owned.delete(caller.account_id, extraction_id)
        logger.info("Extraction deleted | account=%s extraction=%s", caller.account_id, extraction_id)

    async def _require(self, caller: Caller, extraction_id: str) -> Document:
        row = await self._owned.get(caller.account_id, extraction_id)
        if row is None:
            raise NotFoundError(_NOT_FOUND)
        return row

    async def _fetch_or_forget(self, row: Document) -> dict[str, Any] | None:
        try:
            return await self._client.get(row["id"])
        except ExtractionServiceError as exc:
            if exc.status_code == 404:
                return None
            raise


def _with_owner(extraction: dict[str, Any], row: Document) -> dict[str, Any]:
    return {**extraction, "uploaded_by": row["uploaded_by"], "api_key_id": row["api_key_id"]}
