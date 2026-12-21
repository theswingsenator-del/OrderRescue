"""Simulate endpoint: inject a new problem live for demos.

Protected by an admin key. Picks a random order that fits the problem type,
creates the incident data, and returns what happened.
"""

import random
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import (
    CourierEvent,
    CourierStatus,
    CustomerMessage,
    Incident,
    IncidentStatus,
    IncidentType,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
)
from app.schemas import SimulateRequest

router = APIRouter(tags=["simulate"])

NOW = datetime.now(timezone.utc)


def _require_admin(x_admin_key: str = Header(default="")):
    if x_admin_key != settings.admin_key:
        raise HTTPException(status_code=403, detail="Invalid admin key")


@router.post("/simulate", dependencies=[Depends(_require_admin)])
async def simulate_problem(body: SimulateRequest, db: AsyncSession = Depends(get_db)):
    """Inject a problem into a random suitable order. Returns the incident created."""
    problem = body.problem_type

    if problem == IncidentType.stuck_order:
        return await _simulate_stuck_order(db)
    elif problem == IncidentType.payment_failed:
        return await _simulate_payment_failed(db)
    elif problem == IncidentType.delivery_problem:
        return await _simulate_delivery_problem(db)
    elif problem == IncidentType.customer_inquiry:
        return await _simulate_customer_inquiry(db)
    elif problem == IncidentType.duplicate_charge:
        return await _simulate_duplicate_charge(db)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown problem type: {problem}")


async def _pick_order(db: AsyncSession, status: OrderStatus) -> Order:
    result = await db.execute(select(Order).where(Order.status == status).limit(20))
    orders = result.scalars().all()
    if not orders:
        raise HTTPException(status_code=404, detail=f"No {status.value} orders available to simulate")
    return random.choice(list(orders))


async def _simulate_stuck_order(db: AsyncSession) -> dict:
    order = await _pick_order(db, OrderStatus.paid)
    order.updated_at = NOW - timedelta(hours=52)  # make it look stuck
    incident = Incident(
        id=uuid.uuid4(), order_id=order.id,
        incident_type=IncidentType.stuck_order, status=IncidentStatus.open,
        summary=f"[SIMULATED] Order {order.reference} paid 52 hours ago but not shipped.",
    )
    db.add(incident)
    await db.commit()
    return {"incident_id": str(incident.id), "order": order.reference, "type": "stuck_order"}


async def _simulate_payment_failed(db: AsyncSession) -> dict:
    order = await _pick_order(db, OrderStatus.pending)
    payment = Payment(
        id=uuid.uuid4(), order_id=order.id,
        paystack_reference=f"PS-SIM-{uuid.uuid4().hex[:8]}",
        amount_kobo=order.total_kobo,
        status=PaymentStatus.failed, channel="card",
        created_at=NOW,
    )
    incident = Incident(
        id=uuid.uuid4(), order_id=order.id,
        incident_type=IncidentType.payment_failed, status=IncidentStatus.open,
        summary=f"[SIMULATED] Payment failed for order {order.reference}.",
    )
    db.add(payment)
    db.add(incident)
    await db.commit()
    return {"incident_id": str(incident.id), "order": order.reference, "type": "payment_failed"}


async def _simulate_delivery_problem(db: AsyncSession) -> dict:
    order = await _pick_order(db, OrderStatus.shipped)
    tracking = f"TRK-SIM-{uuid.uuid4().hex[:8]}"
    event = CourierEvent(
        id=uuid.uuid4(), order_id=order.id, tracking_code=tracking,
        status=CourierStatus.failed, location="Customer address, Lagos",
        note="[SIMULATED] Customer not available. Delivery failed after 2 attempts.",
        event_time=NOW,
    )
    incident = Incident(
        id=uuid.uuid4(), order_id=order.id,
        incident_type=IncidentType.delivery_problem, status=IncidentStatus.open,
        summary=f"[SIMULATED] Delivery failed for order {order.reference}, tracking {tracking}.",
    )
    db.add(event)
    db.add(incident)
    await db.commit()
    return {"incident_id": str(incident.id), "order": order.reference, "type": "delivery_problem"}


async def _simulate_customer_inquiry(db: AsyncSession) -> dict:
    order = await _pick_order(db, OrderStatus.shipped)
    msg = CustomerMessage(
        id=uuid.uuid4(), order_id=order.id,
        sender_email=order.customer_email, sender_name=order.customer_name,
        subject="Where is my order?",
        body=(
            f"[SIMULATED] Hi, I ordered {order.reference} a while ago and I still haven't received it. "
            f"Can you please check? I'm getting worried. Thank you."
        ),
        received_at=NOW,
    )
    incident = Incident(
        id=uuid.uuid4(), order_id=order.id,
        incident_type=IncidentType.customer_inquiry, status=IncidentStatus.open,
        summary=f"[SIMULATED] Customer {order.customer_name} asking about order {order.reference}.",
    )
    db.add(msg)
    db.add(incident)
    await db.commit()
    return {"incident_id": str(incident.id), "order": order.reference, "type": "customer_inquiry"}


async def _simulate_duplicate_charge(db: AsyncSession) -> dict:
    order = await _pick_order(db, OrderStatus.delivered)
    payment = Payment(
        id=uuid.uuid4(), order_id=order.id,
        paystack_reference=f"PS-SIM-DUP-{uuid.uuid4().hex[:8]}",
        amount_kobo=order.total_kobo,
        status=PaymentStatus.success, channel="card",
        paid_at=NOW, created_at=NOW,
    )
    incident = Incident(
        id=uuid.uuid4(), order_id=order.id,
        incident_type=IncidentType.duplicate_charge, status=IncidentStatus.open,
        summary=f"[SIMULATED] Duplicate charge on order {order.reference}.",
    )
    db.add(payment)
    db.add(incident)
    await db.commit()
    return {"incident_id": str(incident.id), "order": order.reference, "type": "duplicate_charge"}
