"""
GET /health for the accounts app: Postgres, Redis and the extraction service.

Accounts routes:

    POST   /api/auth/signup          create an account and its owner, return tokens
    POST   /api/auth/login
    POST   /api/auth/refresh         rotate the refresh token
    POST   /api/auth/logout          revoke a refresh token
    GET    /api/me                   the signed-in user and their account
    GET    /api/members              everyone in the account
    POST   /api/members              owner and admins
    PATCH  /api/members/{user_id}    owner only: change a role
    DELETE /api/members/{user_id}    owner and admins
    GET    /api/api-keys             owner and admins
    POST   /api/api-keys             owner and admins; the key is shown once
    DELETE /api/api-keys/{key_id}    owner and admins

Billing (Razorpay subscriptions).

    GET   /api/billing                 the plan, its subscription and the plans on sale
    POST  /api/billing/subscription    owner/admin: start buying a plan; returns what Checkout needs
    POST  /api/billing/verify          owner/admin: Checkout's success handler posts here
    POST  /api/billing/cancel          owner/admin: stop renewing at the end of the paid period
    POST  /api/billing/webhook         Razorpay only; signed with the webhook secret

Extractions for one account, forwarded to the extraction service. The same
routes are served twice, with different callers:

    /api/...  the dashboard, signed in with a Bearer token
    /v1/...   the customer API, with `X-API-Key: ep_...`

    POST   /extractions              upload a file (+ doc_type, products) -> 202, or 200 for this account's copy
    GET    /extractions              this account's extractions, newest first
    GET    /extractions/{id}         status; the result once completed
    PATCH  /extractions/{id}/fields  correct fields
    POST   /extractions/{id}/review  confirm the values as they are
    GET    /extractions/{id}/file    the uploaded file, shown beside the values
    GET    /extractions/{id}/export  ?format=json|csv|xlsx
    DELETE /extractions/{id}         owners, admins and API keys
    GET    /doc-types                the supported document types
    GET    /usage                    this month's documents against the plan's limit

Bodies are the extraction service's, plus `uploaded_by` (a user id) and
`api_key_id`. An upload past the plan's monthly limit answers 402.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, Header, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse

from src.app.accounts.auth import (
    ApiKeyServiceDep,
    AuthServiceDep,
    BillingServiceDep,
    CurrentCaller,
    ExtractionAccessDep,
    MemberServiceDep,
    ResourcesDep,
    UsageServiceDep,
    limit_auth_attempts,
)
from src.app.accounts.members import Caller
from src.app.accounts.models import (
    AddMemberRequest,
    ApiKeyListResponse,
    BillingInfo,
    ChangeRoleRequest,
    CreateApiKeyRequest,
    CreatedApiKeyResponse,
    LoginRequest,
    MemberListResponse,
    MeResponse,
    RefreshRequest,
    SignupRequest,
    SubscriptionCheckout,
    TokenResponse,
    UpgradeRequest,
    UsageResponse,
    UserInfo,
    VerifyPaymentRequest,
)
from src.app.documents.routes import CheckResponse, HealthResponse
from src.common.errors import PayloadTooLargeError
from src.common.health import HealthService, HealthStatus
from src.extraction.utils.products import parse_products

# ---- health --------------------------------------------------------------------


router = APIRouter()


@router.get("/health", response_model=HealthResponse, summary="Service health")
async def health(response: Response, resources: ResourcesDep) -> HealthResponse:
    service = HealthService(
        checks={
            "database": resources.database.ping,
            "redis": resources.redis_ping,
            # The documents API: its database, the job queue and file storage (PixelVault).
            "documents": resources.extraction.ping,
        },
        timeout_seconds=resources.settings.app.health_check_timeout,
    )
    report = await service.run()
    if report.status is not HealthStatus.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=report.status,
        version=resources.settings.app.version,
        checks={name: CheckResponse(status=r.status, latency_ms=r.latency_ms) for name, r in report.checks.items()},
    )


# ---- routes --------------------------------------------------------------------


auth_router = APIRouter()
account_router = APIRouter()

_limited = [Depends(limit_auth_attempts)]


@auth_router.post("/signup", response_model=TokenResponse, status_code=201, dependencies=_limited)
async def signup(body: SignupRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.signup(body)


@auth_router.post("/login", response_model=TokenResponse, dependencies=_limited)
async def login(body: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.login(body)


@auth_router.post("/refresh", response_model=TokenResponse, dependencies=_limited)
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.refresh(body.refresh_token)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, service: AuthServiceDep) -> Response:
    await service.logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@account_router.get("/me", response_model=MeResponse)
async def me(caller: CurrentCaller, service: MemberServiceDep) -> MeResponse:
    return service.me(caller)


@account_router.get("/members", response_model=MemberListResponse)
async def list_members(caller: CurrentCaller, service: MemberServiceDep) -> MemberListResponse:
    return MemberListResponse(items=await service.list(caller))


@account_router.post("/members", response_model=UserInfo, status_code=201)
async def add_member(body: AddMemberRequest, caller: CurrentCaller, service: MemberServiceDep) -> UserInfo:
    return await service.add(caller, body)


@account_router.patch("/members/{user_id}", response_model=UserInfo)
async def change_role(
    user_id: str, body: ChangeRoleRequest, caller: CurrentCaller, service: MemberServiceDep
) -> UserInfo:
    return await service.change_role(caller, user_id, body)


@account_router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: str, caller: CurrentCaller, service: MemberServiceDep) -> Response:
    await service.remove(caller, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@account_router.get("/api-keys", response_model=ApiKeyListResponse)
async def list_api_keys(caller: CurrentCaller, service: ApiKeyServiceDep) -> ApiKeyListResponse:
    return ApiKeyListResponse(items=await service.list(caller))


@account_router.post("/api-keys", response_model=CreatedApiKeyResponse, status_code=201)
async def create_api_key(
    body: CreateApiKeyRequest, caller: CurrentCaller, service: ApiKeyServiceDep
) -> CreatedApiKeyResponse:
    return await service.create(caller, body.name)


@account_router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(key_id: str, caller: CurrentCaller, service: ApiKeyServiceDep) -> Response:
    await service.revoke(caller, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- billing -------------------------------------------------------------------


logger = logging.getLogger(__name__)
billing_router = APIRouter()


@billing_router.get("/billing", response_model=BillingInfo)
async def billing(caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return service.info(caller)


@billing_router.post("/billing/subscription", response_model=SubscriptionCheckout, status_code=201)
async def upgrade(body: UpgradeRequest, caller: CurrentCaller, service: BillingServiceDep) -> SubscriptionCheckout:
    return await service.upgrade(caller, body.plan)


@billing_router.post("/billing/verify", response_model=BillingInfo)
async def verify(body: VerifyPaymentRequest, caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return await service.verify(
        caller,
        payment_id=body.razorpay_payment_id,
        subscription_id=body.razorpay_subscription_id,
        signature=body.razorpay_signature,
    )


@billing_router.post("/billing/cancel", response_model=BillingInfo)
async def cancel(caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return await service.cancel(caller)


@billing_router.post("/billing/webhook", include_in_schema=False)
async def webhook(
    request: Request,
    service: BillingServiceDep,
    x_razorpay_signature: str = Header(default=""),
    x_razorpay_event_id: str | None = Header(default=None),
) -> dict[str, str]:
    outcome = await service.webhook(await request.body(), signature=x_razorpay_signature, event_id=x_razorpay_event_id)
    return {"status": outcome}


# ---- extractions ---------------------------------------------------------------

# No `from __future__ import annotations`: the routes below are defined inside build_router, and FastAPI
# must see CallerDep as a real object, not a string naming a local variable.


_CHUNK = 1024 * 1024


async def _read_capped(file: UploadFile, max_mb: int) -> bytes:
    limit = max_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_CHUNK):
        total += len(chunk)
        if total > limit:
            raise PayloadTooLargeError(f"File is larger than {max_mb} MB.")
        chunks.append(chunk)
    return b"".join(chunks)


def build_router(get_caller: Callable[..., Awaitable[Caller]]) -> APIRouter:
    router = APIRouter()
    CallerDep = Annotated[Caller, Depends(get_caller)]

    @router.post(
        "/extractions",
        status_code=status.HTTP_202_ACCEPTED,
        summary="Upload a document and extract it",
        responses={402: {"description": "The plan's monthly document limit is reached"}},
    )
    async def upload(
        caller: CallerDep,
        service: ExtractionAccessDep,
        resources: ResourcesDep,
        file: Annotated[UploadFile, File()],
        doc_type: Annotated[str, Form()] = "invoice",
        products: Annotated[
            str | None,
            Form(description="Optional JSON array of PO/catalogue lines to match line items against"),
        ] = None,
    ) -> JSONResponse:
        if products:
            parse_products(products)  # 400 before the upload counts against the plan
        data = await _read_capped(file, resources.settings.extraction.max_upload_mb)
        body, status_code = await service.upload(
            caller,
            doc_type=doc_type,
            filename=file.filename,
            content_type=file.content_type or "application/octet-stream",
            data=data,
            products=products,
        )
        return JSONResponse(body, status_code=status_code)

    @router.get("/extractions", summary="This account's extractions, newest first")
    async def list_extractions(
        caller: CallerDep,
        service: ExtractionAccessDep,
        doc_type: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
    ) -> dict[str, Any]:
        return await service.list(caller, limit=limit, cursor=cursor, doc_type=doc_type)

    @router.get("/extractions/{extraction_id}", summary="Status and result")
    async def get_extraction(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> dict[str, Any]:
        return await service.get(caller, extraction_id)

    @router.patch("/extractions/{extraction_id}/fields", summary="Correct fields")
    async def correct_fields(
        extraction_id: str,
        caller: CallerDep,
        service: ExtractionAccessDep,
        body: Annotated[dict[str, Any], Body(description="Same body as the extraction service's PATCH .../fields")],
    ) -> dict[str, Any]:
        return await service.correct(caller, extraction_id, body)

    @router.post("/extractions/{extraction_id}/review", summary="Confirm the values as they are")
    async def review_extraction(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> dict[str, Any]:
        return await service.review(caller, extraction_id)

    @router.get("/extractions/{extraction_id}/file", summary="The uploaded file", response_class=Response)
    async def extraction_file(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> Response:
        upstream = await service.file(caller, extraction_id)
        keep = ("content-disposition", "x-content-type-options", "cache-control")
        headers = {name: upstream.headers[name] for name in keep if name in upstream.headers}
        return Response(content=upstream.content, media_type=upstream.headers.get("content-type"), headers=headers)

    @router.get("/extractions/{extraction_id}/export", summary="Download the result", response_class=Response)
    async def export_extraction(
        extraction_id: str,
        caller: CallerDep,
        service: ExtractionAccessDep,
        export_format: Annotated[str, Query(alias="format")] = "json",
    ) -> Response:
        upstream = await service.export(caller, extraction_id, export_format)
        headers = {}
        if "content-disposition" in upstream.headers:
            headers["Content-Disposition"] = upstream.headers["content-disposition"]
        return Response(content=upstream.content, media_type=upstream.headers.get("content-type"), headers=headers)

    @router.delete("/extractions/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete")
    async def delete_extraction(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> Response:
        await service.delete(caller, extraction_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/doc-types", summary="Supported document types")
    async def doc_types(caller: CallerDep, resources: ResourcesDep) -> dict[str, Any]:
        return await resources.extraction.doc_types()

    @router.get("/usage", response_model=UsageResponse, summary="This month's usage against the plan")
    async def usage(caller: CallerDep, service: UsageServiceDep) -> UsageResponse:
        return await service.current(caller)

    return router
