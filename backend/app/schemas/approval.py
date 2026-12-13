from datetime import datetime

from pydantic import Field

from app.schemas.common import CamelModel, Money


class ApprovalRequest(CamelModel):
    """Body of POST /requisitions/{pr_number}/approval. The idempotency key
    travels in the `Idempotency-Key` header, not the body."""

    supplier_id: str = Field(min_length=1, max_length=36)
    note: str = Field(min_length=1, max_length=2000)


class ApprovalRecord(CamelModel):
    id: str
    pr_number: str
    supplier_id: str
    supplier_name: str
    recommended_supplier_id: str | None = None
    overrides_recommendation: bool
    note: str
    total_value: Money | None = None
    approved_by_id: str | None = None
    # Empty only for approvals recorded before sign-in existed.
    approved_by_name: str | None = None
    approved_at: datetime
    requisition_status: str
