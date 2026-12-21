"""Initial schema: orders, payments, courier events, messages, incidents, agent runs, approvals, policy chunks.

Revision ID: 001
Revises:
Create Date: 2026-12-21
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # orders
    op.create_table(
        "orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("reference", sa.String(40), unique=True, nullable=False),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("customer_email", sa.String(200), nullable=False),
        sa.Column("customer_phone", sa.String(30), server_default=""),
        sa.Column("items", JSONB, nullable=False, server_default="[]"),
        sa.Column("total_kobo", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_orders_reference", "orders", ["reference"])

    # payments
    op.create_table(
        "payments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("paystack_reference", sa.String(60), unique=True, nullable=False),
        sa.Column("amount_kobo", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(30), server_default="card"),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_event", JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_payments_order_id", "payments", ["order_id"])

    # courier_events
    op.create_table(
        "courier_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("tracking_code", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("location", sa.String(200), server_default=""),
        sa.Column("note", sa.Text, server_default=""),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_courier_events_order_id", "courier_events", ["order_id"])
    op.create_index("ix_courier_events_tracking_code", "courier_events", ["tracking_code"])

    # customer_messages
    op.create_table(
        "customer_messages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("sender_email", sa.String(200), nullable=False),
        sa.Column("sender_name", sa.String(200), server_default=""),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_processed", sa.Boolean, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_customer_messages_order_id", "customer_messages", ["order_id"])

    # incidents
    op.create_table(
        "incidents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("incident_type", sa.String(30), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="open"),
        sa.Column("summary", sa.Text, server_default=""),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_incidents_order_id", "incidents", ["order_id"])

    # agent_runs
    op.create_table(
        "agent_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", UUID(as_uuid=True), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("trigger", sa.Text, nullable=False),
        sa.Column("tool_calls", JSONB, server_default="[]"),
        sa.Column("retrieved_chunks", JSONB, server_default="[]"),
        sa.Column("model_input", sa.Text, server_default=""),
        sa.Column("model_output", sa.Text, server_default=""),
        sa.Column("action", sa.String(40), nullable=True),
        sa.Column("action_payload", JSONB, server_default="{}"),
        sa.Column("guard_passed", sa.Boolean, nullable=True),
        sa.Column("guard_reason", sa.Text, server_default=""),
        sa.Column("is_retry", sa.Boolean, server_default="false"),
        sa.Column("cost_usd", sa.Float, server_default="0"),
        sa.Column("input_tokens", sa.Integer, server_default="0"),
        sa.Column("output_tokens", sa.Integer, server_default="0"),
        sa.Column("latency_ms", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_agent_runs_incident_id", "agent_runs", ["incident_id"])

    # approval_queue
    op.create_table(
        "approval_queue",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", UUID(as_uuid=True), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("agent_run_id", UUID(as_uuid=True), sa.ForeignKey("agent_runs.id"), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("draft", sa.Text, nullable=False),
        sa.Column("edited_draft", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_approval_queue_incident_id", "approval_queue", ["incident_id"])

    # policy_chunks (RAG)
    op.create_table(
        "policy_chunks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("source_file", sa.String(200), nullable=False),
        sa.Column("heading", sa.String(300), server_default=""),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("embedding_model", sa.String(100), server_default="text-embedding-3-small"),
        sa.Column("embedding", sa.Text, nullable=True),  # replaced below with vector(1536)
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    # pgvector column and index are created via raw SQL for clarity
    op.execute("ALTER TABLE policy_chunks DROP COLUMN embedding")
    op.execute("ALTER TABLE policy_chunks ADD COLUMN embedding vector(1536)")
    op.execute(
        "CREATE INDEX ix_policy_chunks_embedding ON policy_chunks "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 10)"
    )


def downgrade() -> None:
    op.drop_table("policy_chunks")
    op.drop_table("approval_queue")
    op.drop_table("agent_runs")
    op.drop_table("incidents")
    op.drop_table("customer_messages")
    op.drop_table("courier_events")
    op.drop_table("payments")
    op.drop_table("orders")
    op.execute("DROP EXTENSION IF EXISTS vector")
