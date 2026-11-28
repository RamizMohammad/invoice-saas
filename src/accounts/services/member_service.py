"""
The signed-in user and the members of their account.

Who may do what:
    list members         everyone
    add a member         owner and admins; only the owner can add an admin
    change a role        owner only; the owner's own role never changes
    remove a member      owner removes anyone but themselves; admins remove members only
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pymongo.errors import DuplicateKeyError

from src.accounts.models.requests import AddMemberRequest, ChangeRoleRequest
from src.accounts.models.responses import AccountInfo, MeResponse, UserInfo
from src.accounts.models.roles import Role
from src.accounts.repositories.account_repository import AccountRepository
from src.accounts.repositories.refresh_token_repository import RefreshTokenRepository
from src.accounts.repositories.user_repository import UserRepository
from src.accounts.security.passwords import hash_password
from src.accounts.services.auth_service import EMAIL_TAKEN, check_password_length
from src.accounts.settings import AuthSettings
from src.common.db.repository import Document
from src.common.errors.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError

logger = logging.getLogger(__name__)

_MEMBER_NOT_FOUND = "Member not found."


@dataclass(frozen=True)
class Caller:
    """The signed-in user, as read from the database for this request."""

    user: Document
    account: Document

    @property
    def role(self) -> Role:
        return Role(self.user["role"])

    @property
    def account_id(self) -> str:
        return self.account["_id"]


class MemberService:
    def __init__(
        self,
        *,
        settings: AuthSettings,
        accounts: AccountRepository,
        users: UserRepository,
        refresh_tokens: RefreshTokenRepository,
    ) -> None:
        self._settings = settings
        self._accounts = accounts
        self._users = users
        self._refresh_tokens = refresh_tokens

    def me(self, caller: Caller) -> MeResponse:
        account = caller.account
        return MeResponse(
            user=UserInfo.of(caller.user),
            account=AccountInfo(id=account["_id"], name=account["name"], status=account["status"]),
        )

    async def list(self, caller: Caller) -> list[UserInfo]:
        return [UserInfo.of(user) for user in await self._users.list_members(caller.account_id)]

    async def add(self, caller: Caller, request: AddMemberRequest) -> UserInfo:
        _require(caller, Role.OWNER, Role.ADMIN)
        if request.role == Role.ADMIN and caller.role is not Role.OWNER:
            raise ForbiddenError("Only the owner can add an admin.")
        check_password_length(request.password, self._settings)
        if await self._users.email_exists(request.email):
            raise ConflictError(EMAIL_TAKEN)

        try:
            user = await self._users.create(
                caller.account_id,
                email=request.email,
                name=request.name,
                password_hash=await hash_password(request.password),
                role=request.role,
            )
        except DuplicateKeyError as exc:
            raise ConflictError(EMAIL_TAKEN) from exc
        logger.info("Member added | account=%s user=%s role=%s", caller.account_id, user["_id"], request.role)
        return UserInfo.of(user)

    async def change_role(self, caller: Caller, user_id: str, request: ChangeRoleRequest) -> UserInfo:
        _require(caller, Role.OWNER)
        target = await self._member(caller, user_id)
        if target["role"] == Role.OWNER:
            raise BadRequestError("The owner's role cannot be changed.")
        updated = await self._users.update(user_id, {"role": request.role})
        if updated is None:
            raise NotFoundError(_MEMBER_NOT_FOUND)
        logger.info("Role changed | account=%s user=%s role=%s", caller.account_id, user_id, request.role)
        return UserInfo.of(updated)

    async def remove(self, caller: Caller, user_id: str) -> None:
        _require(caller, Role.OWNER, Role.ADMIN)
        target = await self._member(caller, user_id)
        if target["role"] == Role.OWNER:
            raise BadRequestError("The owner cannot be removed.")
        if caller.role is Role.ADMIN and target["role"] != Role.MEMBER:
            raise ForbiddenError("Admins can only remove members.")
        if await self._users.delete_member(caller.account_id, user_id):
            await self._refresh_tokens.revoke_all_for_user(user_id)
            logger.info("Member removed | account=%s user=%s", caller.account_id, user_id)

    async def _member(self, caller: Caller, user_id: str) -> Document:
        target = await self._users.get_member(caller.account_id, user_id)
        if target is None:
            raise NotFoundError(_MEMBER_NOT_FOUND)
        return target


def _require(caller: Caller, *roles: Role) -> None:
    if caller.role not in roles:
        raise ForbiddenError("Your role does not allow this action.")
