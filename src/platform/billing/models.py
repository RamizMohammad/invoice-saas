from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class PlanOption(BaseModel):
    name: str
    display_name: str
    monthly_requests: int | None = Field(description="Extraction requests per billing period; null is unlimited")
    purchasable: bool = Field(description="Can be bought through Checkout")
    current: bool


class PlanListResponse(BaseModel):
    items: list[PlanOption]


class CheckoutRequest(BaseModel):
    plan: str


class RedirectResponse(BaseModel):
    url: str


class UsageTotals(BaseModel):
    period_start: datetime
    period_end: datetime
    requests_processed: int = Field(description="Billable extraction requests this period")
    requests_in_progress: int = Field(description="Extractions queued or running now")
    requests_limit: int | None
    requests_remaining: int | None
    documents_processed: int
    pages_processed: int = Field(description="Informational; billing counts requests")


class UsageDay(BaseModel):
    day: date
    engine: str | None
    doc_type: str | None
    runs: int
    pages: int = Field(description="Pages of billable runs")
    input_tokens: int
    output_tokens: int
    cost_usd: float


class UsageResponse(BaseModel):
    current_period: UsageTotals
    start: datetime
    end: datetime
    breakdown: list[UsageDay]
