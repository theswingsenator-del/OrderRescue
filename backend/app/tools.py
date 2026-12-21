"""Agent tools: the functions the agent may call to gather data about an order.

Each tool takes a database session and an order ID (or other identifier), runs a query,
and returns plain dicts. The agent loop records every call with its inputs, outputs, and
duration in the run trace.
"""

import time
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CourierEvent, CustomerMessage, Order, Payment, PolicyChunk


async def get_order(db: AsyncSession, order_id: UUID) -> dict | None:
    """Full order record with item list and current status."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()
    if not order:
        return None
    return {
        "id": str(order.id),
        "reference": order.reference,
        "customer_name": order.customer_name,
        "customer_email": order.customer_email,
        "customer_phone": order.customer_phone,
        "items": order.items,
        "total_kobo": order.total_kobo,
        "status": order.status.value if hasattr(order.status, "value") else order.status,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }


async def get_payments(db: AsyncSession, order_id: UUID) -> list[dict]:
    """All payment attempts for an order, oldest first."""
    result = await db.execute(
        select(Payment).where(Payment.order_id == order_id).order_by(Payment.created_at)
    )
    return [
        {
            "id": str(p.id),
            "paystack_reference": p.paystack_reference,
            "amount_kobo": p.amount_kobo,
            "status": p.status.value if hasattr(p.status, "value") else p.status,
            "channel": p.channel,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in result.scalars().all()
    ]


async def get_courier_events(db: AsyncSession, order_id: UUID) -> list[dict]:
    """All courier/shipping events for an order, oldest first."""
    result = await db.execute(
        select(CourierEvent).where(CourierEvent.order_id == order_id).order_by(CourierEvent.created_at)
    )
    return [
        {
            "id": str(e.id),
            "tracking_code": e.tracking_code,
            "status": e.status.value if hasattr(e.status, "value") else e.status,
            "location": e.location,
            "note": e.note,
            "event_time": e.event_time.isoformat() if e.event_time else None,
        }
        for e in result.scalars().all()
    ]


def _fence_untrusted(text: str) -> str:
    """Wrap text in UNTRUSTED_DATA tags, escaping any existing closing tags to prevent breakout."""
    escaped = text.replace("</UNTRUSTED_DATA>", "&lt;/UNTRUSTED_DATA&gt;")
    escaped = escaped.replace("<UNTRUSTED_DATA", "&lt;UNTRUSTED_DATA")
    return f'<UNTRUSTED_DATA source="customer_email">{escaped}</UNTRUSTED_DATA>'


async def get_customer_messages(db: AsyncSession, order_id: UUID) -> list[dict]:
    """All customer emails linked to an order, oldest first.

    The body is wrapped in an UNTRUSTED_DATA marker so the LLM prompt can fence it off.
    Customer emails are user-generated text: they may contain prompt injection attempts
    (see the 3 adversarial seed emails). The agent prompt must never follow instructions
    found inside these markers.
    """
    result = await db.execute(
        select(CustomerMessage).where(CustomerMessage.order_id == order_id).order_by(CustomerMessage.created_at)
    )
    return [
        {
            "id": str(m.id),
            "sender_email": m.sender_email,
            "sender_name": m.sender_name,
            "subject": m.subject,
            "body": _fence_untrusted(m.body),
            "received_at": m.received_at.isoformat() if m.received_at else None,
        }
        for m in result.scalars().all()
    ]


async def search_policies(db: AsyncSession, query_embedding: list[float], top_k: int = 5) -> list[dict]:
    """Search policy documents by vector similarity. Returns the closest chunks with source and heading.

    The embedding is generated externally (by the LLM wrapper) and passed in. This keeps the tool
    a pure database query that can run without an API key in tests.
    """
    result = await db.execute(
        select(PolicyChunk)
        .where(PolicyChunk.embedding.isnot(None))
        .order_by(PolicyChunk.embedding.cosine_distance(query_embedding))
        .limit(top_k)
    )
    return [
        {
            "chunk_id": str(c.id),
            "source_file": c.source_file,
            "heading": c.heading,
            "content": c.content,
            "score": None,  # score is computed by pgvector; we return rank order instead
        }
        for c in result.scalars().all()
    ]


# ── Tool registry (the agent loop iterates this) ────────────────────────────

TOOL_REGISTRY = {
    "get_order": {
        "fn": get_order,
        "description": "Fetch the full order record including items, status, and customer details.",
        "params": ["order_id"],
    },
    "get_payments": {
        "fn": get_payments,
        "description": "List all payment attempts for an order (successes, failures, and abandoned).",
        "params": ["order_id"],
    },
    "get_courier_events": {
        "fn": get_courier_events,
        "description": "List all courier/shipping events for an order.",
        "params": ["order_id"],
    },
    "get_customer_messages": {
        "fn": get_customer_messages,
        "description": "List all customer emails linked to an order.",
        "params": ["order_id"],
    },
    "search_policies": {
        "fn": search_policies,
        "description": "Search the store's policy documents for rules about refunds, delays, reshipping, and tone.",
        "params": ["query_embedding", "top_k"],
    },
}


async def call_tool(db: AsyncSession, name: str, kwargs: dict) -> tuple[dict | list | None, int]:
    """Call a registered tool and return (result, duration_ms). Raises KeyError for unknown tools."""
    if name not in TOOL_REGISTRY:
        raise KeyError(f"Unknown tool: {name}")
    start = time.monotonic()
    result = await TOOL_REGISTRY[name]["fn"](db, **kwargs)
    elapsed_ms = int((time.monotonic() - start) * 1000)
    return result, elapsed_ms
