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

from src.accounts.models.requests import AddMemberRequest, ChangeRoleRequest
from src.accounts.models.responses import AccountInfo, MeResponse, UserInfo
from src.accounts.models.roles import Role
from src.accounts.repositories.account_repository import AccountRepository
from src.accounts.repositories.refresh_token_repository import RefreshTokenRepository
from src.accounts.repositories.user_repository import UserRepository
from src.accounts.security.passwords import hash_password
from src.accounts.services.auth_service import EMAIL_TAKEN, check_password_length
from src.accounts.settings import AuthSettings
from src.common.db.repository import Document, DuplicateError
from src.common.errors.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError

logger = logging.getLogger(__name__)

_MEMBER_NOT_FOUND = "Member not found."


@dataclass(frozen=True)
class Caller:
    """
    Who is calling, as read from the database for this request: a signed-in
    user (dashboard, Bearer token) or an API key (customer API, X-API-Key).
    """

    account: Document
    user: Document | None = None
    api_key: Document | None = None

    @property
    def role(self) -> Role:
        # An API key acts for its account with admin rights over extractions. It never reaches the
        # member or key routes, which only accept a signed-in user.
        return Role(self.user["role"]) if self.user is not None else Role.ADMIN

    @property
    def user_id(self) -> str | None:
        return self.user["id"] if self.user is not None else None

    @property
    def api_key_id(self) -> str | None:
        return self.api_key["id"] if self.api_key is not None else None

    @property
    def account_id(self) -> str:
        return self.account["id"]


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
            account=AccountInfo(id=account["id"], name=account["name"], status=account["status"], plan=account["plan"]),
        )

    async def list(self, caller: Caller) -> list[UserInfo]:
        return [UserInfo.of(user) for user in await self._users.list_members(caller.account_id)]

    async def add(self, caller: Caller, request: AddMemberRequest) -> UserInfo:
        require_role(caller, Role.OWNER, Role.ADMIN)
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
        except DuplicateError as exc:
            raise ConflictError(EMAIL_TAKEN) from exc
        logger.info("Member added | account=%s user=%s role=%s", caller.account_id, user["id"], request.role)
        return UserInfo.of(user)

    async def change_role(self, caller: Caller, user_id: str, request: ChangeRoleRequest) -> UserInfo:
        require_role(caller, Role.OWNER)
        target = await self._member(caller, user_id)
        if target["role"] == Role.OWNER:
            raise BadRequestError("The owner's role cannot be changed.")
        updated = await self._users.update(user_id, {"role": request.role})
        if updated is None:
            raise NotFoundError(_MEMBER_NOT_FOUND)
        logger.info("Role changed | account=%s user=%s role=%s", caller.account_id, user_id, request.role)
        return UserInfo.of(updated)

    async def remove(self, caller: Caller, user_id: str) -> None:
        require_role(caller, Role.OWNER, Role.ADMIN)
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


def require_role(caller: Caller, *roles: Role) -> None:
    if caller.role not in roles:
        raise ForbiddenError("Your role does not allow this action.")
