"""SQLAlchemy models for OrderRescue.

Tables:
  orders          – the store's orders
  payments        – Paystack payment events (one order can have multiple attempts)
  courier_events  – shipping status updates from the courier
  customer_messages – inbound emails from customers
  incidents       – problems the agent detected
  agent_runs      – full trace of each agent run
  approval_queue  – actions waiting for human approval
  policy_chunks   – RAG: embedded policy text (pgvector)
"""

import enum
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


# ── Enums ────────────────────────────────────────────────────────────────────


class OrderStatus(str, enum.Enum):
    pending = "pending"
    paid = "paid"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"
    refunded = "refunded"


class PaymentStatus(str, enum.Enum):
    success = "success"
    failed = "failed"
    abandoned = "abandoned"


class CourierStatus(str, enum.Enum):
    picked_up = "picked_up"
    in_transit = "in_transit"
    delivered = "delivered"
    failed = "failed"
    returned = "returned"


class IncidentType(str, enum.Enum):
    stuck_order = "stuck_order"            # paid but not shipped after 48h
    payment_failed = "payment_failed"      # charge failed or abandoned
    delivery_problem = "delivery_problem"  # courier late or failed
    customer_inquiry = "customer_inquiry"  # "where is my order?"
    duplicate_charge = "duplicate_charge"  # two successful charges for one cart


class IncidentStatus(str, enum.Enum):
    open = "open"
    investigating = "investigating"
    awaiting_approval = "awaiting_approval"
    resolved = "resolved"
    dismissed = "dismissed"


class ApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    edited = "edited"      # approved after the human changed the draft
    rejected = "rejected"


class ActionType(str, enum.Enum):
    open_ticket = "open_ticket"
    draft_customer_message = "draft_customer_message"
    flag_refund_for_review = "flag_refund_for_review"
    retry_payment_link_draft = "retry_payment_link_draft"
    no_action = "no_action"


# ── Tables ───────────────────────────────────────────────────────────────────


class Order(Base):
    __tablename__ = "orders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference = Column(String(40), unique=True, nullable=False, index=True)
    customer_name = Column(String(200), nullable=False)
    customer_email = Column(String(200), nullable=False)
    customer_phone = Column(String(30), default="")
    items = Column(JSONB, nullable=False, default=list)      # [{name, qty, price_kobo}]
    total_kobo = Column(Integer, nullable=False)              # amount in kobo (₦1 = 100 kobo)
    status = Column(Enum(OrderStatus, native_enum=False), nullable=False, default=OrderStatus.pending)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    payments = relationship("Payment", back_populates="order", order_by="Payment.created_at")
    courier_events = relationship("CourierEvent", back_populates="order", order_by="CourierEvent.created_at")
    customer_messages = relationship("CustomerMessage", back_populates="order", order_by="CustomerMessage.created_at")
    incidents = relationship("Incident", back_populates="order", order_by="Incident.created_at")


class Payment(Base):
    __tablename__ = "payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    paystack_reference = Column(String(60), unique=True, nullable=False)
    amount_kobo = Column(Integer, nullable=False)
    status = Column(Enum(PaymentStatus, native_enum=False), nullable=False)
    channel = Column(String(30), default="card")          # card, bank, ussd, etc.
    paid_at = Column(DateTime(timezone=True), nullable=True)
    raw_event = Column(JSONB, default=dict)                # the full webhook payload
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    order = relationship("Order", back_populates="payments")


class CourierEvent(Base):
    __tablename__ = "courier_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    tracking_code = Column(String(40), nullable=False, index=True)
    status = Column(Enum(CourierStatus, native_enum=False), nullable=False)
    location = Column(String(200), default="")
    note = Column(Text, default="")
    event_time = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    order = relationship("Order", back_populates="courier_events")


class CustomerMessage(Base):
    __tablename__ = "customer_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True, index=True)
    sender_email = Column(String(200), nullable=False)
    sender_name = Column(String(200), default="")
    subject = Column(String(300), nullable=False)
    body = Column(Text, nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False)
    is_processed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    order = relationship("Order", back_populates="customer_messages")


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    incident_type = Column(Enum(IncidentType, native_enum=False), nullable=False)
    status = Column(Enum(IncidentStatus, native_enum=False), nullable=False, default=IncidentStatus.open)
    summary = Column(Text, default="")
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    order = relationship("Order", back_populates="incidents")
    agent_runs = relationship("AgentRun", back_populates="incident", order_by="AgentRun.created_at")
    approvals = relationship("ApprovalQueueItem", back_populates="incident", order_by="ApprovalQueueItem.created_at")


class AgentRun(Base):
    """Full trace of one agent run: what triggered it, what it gathered, what the model said, and the outcome."""
    __tablename__ = "agent_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False, index=True)
    trigger = Column(Text, nullable=False)                 # what started this run
    tool_calls = Column(JSONB, default=list)               # [{name, input, output, duration_ms}]
    retrieved_chunks = Column(JSONB, default=list)          # [{chunk_id, text, source, heading, score}]
    model_input = Column(Text, default="")                 # the prompt sent to the LLM
    model_output = Column(Text, default="")                # raw model response
    action = Column(Enum(ActionType, native_enum=False), nullable=True)
    action_payload = Column(JSONB, default=dict)           # the structured action data
    guard_passed = Column(Boolean, nullable=True)
    guard_reason = Column(Text, default="")                # why the guard rejected (if it did)
    is_retry = Column(Boolean, default=False)
    cost_usd = Column(Float, default=0.0)
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    incident = relationship("Incident", back_populates="agent_runs")


class ApprovalQueueItem(Base):
    __tablename__ = "approval_queue"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False, index=True)
    agent_run_id = Column(UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=False)
    action = Column(Enum(ActionType, native_enum=False), nullable=False)
    draft = Column(Text, nullable=False)                   # the message or action details
    edited_draft = Column(Text, nullable=True)             # if the human changed it
    status = Column(Enum(ApprovalStatus, native_enum=False), nullable=False, default=ApprovalStatus.pending)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    incident = relationship("Incident", back_populates="approvals")
    agent_run = relationship("AgentRun")


class PolicyChunk(Base):
    """RAG: store policy documents chunked and embedded into pgvector.

    The embedding model is fixed to Gemini gemini-embedding-001 (truncated to 768 dims via
    outputDimensionality) even when the chat model switches between providers. Storing the model
    name on each chunk means a future migration to a different embedding model can re-embed only
    the chunks that need it.
    """
    __tablename__ = "policy_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_file = Column(String(200), nullable=False)      # e.g. "policies/refunds.md"
    heading = Column(String(300), default="")               # the section heading
    content = Column(Text, nullable=False)                  # the chunk text
    embedding_model = Column(String(100), default="models/gemini-embedding-001")  # which model made this vector
    embedding = Column(Vector(768), nullable=True)          # gemini-embedding-001 truncated to 768 dims
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_policy_chunks_embedding", embedding, postgresql_using="ivfflat",
              postgresql_with={"lists": 10}, postgresql_ops={"embedding": "vector_cosine_ops"}),
    )
