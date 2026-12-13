from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.core.india import normalize_email, normalize_gstin, normalize_phone, normalize_state_code
from app.schemas.common import CamelModel, Money, RiskLevel

SupplierApprovalStatus = Literal[
    "APPROVED",
    "PENDING_APPROVAL",
    "SUSPENDED",
]

PerformanceTrend = Literal[
    "IMPROVING",
    "STABLE",
    "DECLINING",
]


class SupplierScoreBreakdown(CamelModel):
    """Deterministic supplier score.

    This is procurement truth and must never be generated
    or overridden by an LLM.
    """

    overall: float
    price: float
    quality: float
    delivery: float
    commercial: float
    config_version: str


class SupplierPerformanceMetrics(CamelModel):
    on_time_delivery_rate: float
    quality_acceptance_rate: float
    response_rate: float
    average_unit_price: Money | None = None
    total_purchases: int
    sample_size_units: int | None = None
    sample_size_transactions: int
    measured_at: datetime


ContactSource = Literal["ADDED_BY_BUYER", "IMPORTED"]


class SupplierContact(CamelModel):
    id: str
    name: str
    email: str | None = None
    phone: str | None = None
    is_primary: bool
    obtained_via: ContactSource
    obtained_at: datetime


class Supplier(CamelModel):
    id: str
    code: str
    name: str
    approval_status: SupplierApprovalStatus
    risk_level: RiskLevel
    categories: list[str]
    performance: SupplierPerformanceMetrics | None = None
    # Only for suppliers with purchase history: without it every component
    # but price would score zero, which reads as "bad" rather than "unknown".
    score_breakdown: SupplierScoreBreakdown | None = None
    gstin: str | None = None
    state_code: str | None = None
    contacts: list[SupplierContact] = []


class SupplierContactInput(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = None
    phone: str | None = None
    is_primary: bool = False

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @model_validator(mode="after")
    def _reachable(self) -> "SupplierContactInput":
        if not (self.email or self.phone):
            raise ValueError("Give an email address or a WhatsApp number.")
        return self


class SupplierContactUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = None
    phone: str | None = None
    is_primary: bool | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)


class SupplierFields(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    code: str | None = Field(default=None, pattern=r"^[A-Z0-9][A-Z0-9-]{1,48}$")
    categories: list[str] | None = Field(default=None, max_length=20)
    gstin: str | None = None
    state_code: str | None = None
    approval_status: SupplierApprovalStatus | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().upper()
            return value or None
        return value

    @field_validator("categories")
    @classmethod
    def _categories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for item in value:
            item = item.strip()
            if not item:
                continue
            if len(item) > 60:
                raise ValueError("Keep each category under 60 characters.")
            if item.lower() not in (c.lower() for c in cleaned):
                cleaned.append(item)
        return cleaned

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, value: str | None) -> str | None:
        return normalize_gstin(value)

    @field_validator("state_code")
    @classmethod
    def _state(cls, value: str | None) -> str | None:
        return normalize_state_code(value)

    @model_validator(mode="after")
    def _state_from_gstin(self) -> "SupplierFields":
        if self.gstin:
            if self.state_code and self.state_code != self.gstin[:2]:
                raise ValueError("The state doesn't match the GSTIN, whose first two digits are its state code.")
            self.state_code = self.gstin[:2]
        return self


class SupplierCreate(SupplierFields):
    name: str = Field(min_length=1, max_length=200)
    approval_status: SupplierApprovalStatus = "APPROVED"
    contact: SupplierContactInput | None = None


class SupplierUpdate(SupplierFields):
    pass


class SupplierImportRow(CamelModel):
    row: int
    name: str
    status: Literal["create", "skip", "error"]
    message: str | None = None


class SupplierImportResult(CamelModel):
    applied: bool
    created: int
    skipped: int
    errors: int
    rows: list[SupplierImportRow]


class SupplierPerformanceTrends(CamelModel):
    price: PerformanceTrend
    delivery: PerformanceTrend
    quality: PerformanceTrend


class SupplierPricePoint(CamelModel):
    date: date
    unit_price: Money
    po_reference: str


class SupplierTransaction(CamelModel):
    id: str
    po_reference: str
    material_name: str
    unit_price: Money
    delivered_on_time: bool
    quality_accepted: bool
    occurred_at: date


class SupplierDetailData(CamelModel):
    """Data contract for GET /suppliers/{slug}. Performance and score are
    empty for a supplier with no purchase history yet."""

    supplier: Supplier
    performance: SupplierPerformanceMetrics | None = None
    score_breakdown: SupplierScoreBreakdown | None = None
    trends: SupplierPerformanceTrends
    price_history: list[SupplierPricePoint]
    recent_transactions: list[SupplierTransaction]


class SupplierShortlistCandidate(CamelModel):
    supplier: Supplier
    rank: int
    ai_score: float
    quoted_unit_price: Money | None = None
    historical_median_price: Money | None = None
    reasons: list[str]