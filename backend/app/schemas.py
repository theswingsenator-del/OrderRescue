"""Pydantic schemas for request/response validation."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.models import (
    ActionType,
    ApprovalStatus,
    CourierStatus,
    IncidentStatus,
    IncidentType,
    OrderStatus,
    PaymentStatus,
)


# ── Orders ───────────────────────────────────────────────────────────────────


class OrderItem(BaseModel):
    name: str
    qty: int
    price_kobo: int


class OrderOut(BaseModel):
    id: UUID
    reference: str
    customer_name: str
    customer_email: str
    items: list[OrderItem]
    total_kobo: int
    status: OrderStatus
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Payments ─────────────────────────────────────────────────────────────────


class PaymentOut(BaseModel):
    id: UUID
    order_id: UUID
    paystack_reference: str
    amount_kobo: int
    status: PaymentStatus
    channel: str
    paid_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Courier ──────────────────────────────────────────────────────────────────


class CourierEventOut(BaseModel):
    id: UUID
    order_id: UUID
    tracking_code: str
    status: CourierStatus
    location: str
    note: str
    event_time: datetime

    model_config = {"from_attributes": True}


# ── Customer Messages ────────────────────────────────────────────────────────


class CustomerMessageOut(BaseModel):
    id: UUID
    order_id: UUID | None
    sender_email: str
    sender_name: str
    subject: str
    body: str
    received_at: datetime

    model_config = {"from_attributes": True}


# ── Incidents ────────────────────────────────────────────────────────────────


class IncidentOut(BaseModel):
    id: UUID
    order_id: UUID
    incident_type: IncidentType
    status: IncidentStatus
    summary: str
    created_at: datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


# ── Agent Runs ───────────────────────────────────────────────────────────────


class AgentRunOut(BaseModel):
    id: UUID
    incident_id: UUID
    trigger: str
    tool_calls: list[dict[str, Any]]
    retrieved_chunks: list[dict[str, Any]]
    model_output: str
    action: ActionType | None
    action_payload: dict[str, Any]
    guard_passed: bool | None
    guard_reason: str
    is_retry: bool
    cost_usd: float
    input_tokens: int
    output_tokens: int
    latency_ms: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Approval Queue ───────────────────────────────────────────────────────────


class ApprovalQueueOut(BaseModel):
    id: UUID
    incident_id: UUID
    agent_run_id: UUID
    action: ActionType
    draft: str
    edited_draft: str | None
    status: ApprovalStatus
    created_at: datetime
    reviewed_at: datetime | None

    model_config = {"from_attributes": True}


class ApprovalAction(BaseModel):
    status: ApprovalStatus  # approved, edited, or rejected
    edited_draft: str | None = None


# ── Paystack Webhook ─────────────────────────────────────────────────────────


class PaystackWebhookBody(BaseModel):
    """Minimal shape of a Paystack webhook event. We only handle charge.success and charge.failed."""
    event: str
    data: dict[str, Any]


# ── Simulate ─────────────────────────────────────────────────────────────────


class SimulateRequest(BaseModel):
    """Inject a problem for demo purposes."""
    problem_type: IncidentType
