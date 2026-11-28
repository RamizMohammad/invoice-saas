from __future__ import annotations

from src.common.auth.principal import Principal
from src.common.config.settings import BillingSettings
from src.common.errors.exceptions import UnauthorizedError
from src.platform.account.models.response_models import MeResponse, PlanInfo, TenantInfo, UsageInfo, UserInfo
from src.platform.account.repositories.tenant_repository import TenantRepository
from src.platform.account.repositories.user_repository import UserRepository
from src.platform.billing.service import BillingService


class AccountService:
    def __init__(
        self, *, tenants: TenantRepository, users: UserRepository, billing: BillingService, plans: BillingSettings
    ) -> None:
        self._tenants = tenants
        self._users = users
        self._billing = billing
        self._plans = plans

    async def me(self, principal: Principal) -> MeResponse:
        user = await self._users.get(principal.tenant_id, principal.user_id or "")
        tenant = await self._tenants.get(principal.tenant_id)
        if user is None or tenant is None:
            raise UnauthorizedError("This account no longer exists.")

        plan = self._plans.plan(tenant["plan"])
        billing = tenant.get("billing") or {}
        usage = await self._billing.usage(tenant["_id"], tenant)
        return MeResponse(
            user=UserInfo(id=user["_id"], email=user["email"], name=user["name"], role=user["role"]),
            tenant=TenantInfo(id=tenant["_id"], name=tenant["name"], status=tenant["status"]),
            plan=PlanInfo(
                name=tenant["plan"],
                display_name=plan.display_name,
                monthly_requests=plan.monthly_requests,
                subscription_status=billing.get("subscription_status"),
                cancel_at_period_end=bool(billing.get("cancel_at_period_end")),
            ),
            usage=UsageInfo(**usage.model_dump()),
        )
