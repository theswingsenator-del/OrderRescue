"""Scheduled checker: scans for problems that webhooks alone can't catch.

Runs every 30 minutes (or on demand). Detects:
  1. Stuck orders: paid but not shipped after 48 hours.
  2. Delivery problems: courier marked a delivery as failed or returned.
  3. Customer inquiries: unprocessed emails asking about an order.

Each problem becomes an Incident if one doesn't already exist for that order and type.

"now" is injectable on every function so the 48-hour rule is deterministic in tests.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CourierEvent,
    CourierStatus,
    CustomerMessage,
    Incident,
    IncidentStatus,
    IncidentType,
    Order,
    OrderStatus,
)

# How long after payment before we flag a stuck order
STUCK_THRESHOLD = timedelta(hours=48)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _has_open_incident(db: AsyncSession, order_id, incident_type: IncidentType) -> bool:
    """True if an open or investigating incident of this type already exists for the order."""
    result = await db.execute(
        select(exists().where(
            and_(
                Incident.order_id == order_id,
                Incident.incident_type == incident_type,
                Incident.status.in_([IncidentStatus.open, IncidentStatus.investigating,
                                     IncidentStatus.awaiting_approval]),
            )
        ))
    )
    return result.scalar()


async def check_stuck_orders(db: AsyncSession, *, now: datetime | None = None) -> list[str]:
    """Find orders that were paid more than 48 hours ago but never shipped."""
    now = now or _utcnow()
    cutoff = now - STUCK_THRESHOLD
    result = await db.execute(
        select(Order).where(
            Order.status == OrderStatus.paid,
            Order.updated_at <= cutoff,
        )
    )
    created = []
    for order in result.scalars().all():
        if await _has_open_incident(db, order.id, IncidentType.stuck_order):
            continue
        incident = Incident(
            id=uuid.uuid4(),
            order_id=order.id,
            incident_type=IncidentType.stuck_order,
            status=IncidentStatus.open,
            summary=(
                f"Order {order.reference} was paid on "
                f"{order.updated_at.strftime('%Y-%m-%d %H:%M')} UTC "
                f"but has not been shipped after {STUCK_THRESHOLD.total_seconds() / 3600:.0f} hours."
            ),
        )
        db.add(incident)
        created.append(order.reference)
    if created:
        await db.commit()
    return created


async def check_delivery_problems(db: AsyncSession) -> list[str]:
    """Find courier events marked as failed or returned with no open incident."""
    result = await db.execute(
        select(CourierEvent).where(
            CourierEvent.status.in_([CourierStatus.failed, CourierStatus.returned])
        )
    )
    created = []
    for event in result.scalars().all():
        if await _has_open_incident(db, event.order_id, IncidentType.delivery_problem):
            continue
        incident = Incident(
            id=uuid.uuid4(),
            order_id=event.order_id,
            incident_type=IncidentType.delivery_problem,
            status=IncidentStatus.open,
            summary=(
                f"Courier event for tracking {event.tracking_code}: "
                f"status is {event.status.value}. "
                f"Note: {event.note or 'none'}."
            ),
        )
        db.add(incident)
        created.append(event.tracking_code)
    if created:
        await db.commit()
    return created


async def check_customer_inquiries(db: AsyncSession) -> list[str]:
    """Find unprocessed customer messages and create incidents for them."""
    result = await db.execute(
        select(CustomerMessage).where(CustomerMessage.is_processed == False)  # noqa: E712
    )
    created = []
    for msg in result.scalars().all():
        if msg.order_id and await _has_open_incident(db, msg.order_id, IncidentType.customer_inquiry):
            continue
        # If no order_id linked, still create an incident (agent will try to match)
        incident = Incident(
            id=uuid.uuid4(),
            order_id=msg.order_id,
            incident_type=IncidentType.customer_inquiry,
            status=IncidentStatus.open,
            summary=f"Customer {msg.sender_name or msg.sender_email} asked: \"{msg.subject}\"",
        )
        db.add(incident)
        msg.is_processed = True
        created.append(msg.sender_email)
    if created:
        await db.commit()
    return created


async def run_all_checks(db: AsyncSession, *, now: datetime | None = None) -> dict:
    """Run every checker and return a summary of what was found."""
    stuck = await check_stuck_orders(db, now=now)
    delivery = await check_delivery_problems(db)
    inquiries = await check_customer_inquiries(db)
    return {
        "stuck_orders": stuck,
        "delivery_problems": delivery,
        "customer_inquiries": inquiries,
        "total_new_incidents": len(stuck) + len(delivery) + len(inquiries),
    }
