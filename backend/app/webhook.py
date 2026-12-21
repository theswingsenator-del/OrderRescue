"""Paystack webhook endpoint.

Verifies the signature using HMAC-SHA512 (Paystack's scheme), then records the payment event
and flags incidents when something looks wrong.

Paystack sends:
  - charge.success → payment succeeded
  - charge.failed  → payment failed

We also detect:
  - Duplicate charges: two successful payments for the same order
  - Abandoned carts: handled by the scheduled checker, not the webhook
"""

import hashlib
import hmac
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import (
    Incident,
    IncidentStatus,
    IncidentType,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
)

router = APIRouter(tags=["webhook"])


def verify_paystack_signature(body: bytes, signature: str, secret: str) -> bool:
    """Verify Paystack's HMAC-SHA512 signature on the raw request body."""
    expected = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/webhook/paystack")
async def paystack_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_paystack_signature: str = Header(default=""),
):
    raw_body = await request.body()

    # Verify signature
    if not verify_paystack_signature(raw_body, x_paystack_signature, settings.paystack_secret):
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(raw_body)
    event_type = payload.get("event", "")
    data = payload.get("data", {})

    if event_type not in ("charge.success", "charge.failed"):
        return {"status": "ignored", "event": event_type}

    # Find the order by reference (Paystack sends the reference we gave it)
    order_ref = data.get("reference", "") or data.get("metadata", {}).get("order_reference", "")
    if not order_ref:
        raise HTTPException(status_code=400, detail="No order reference in payload")

    result = await db.execute(select(Order).where(Order.reference == order_ref))
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_ref} not found")

    # Determine payment status
    if event_type == "charge.success":
        pay_status = PaymentStatus.success
        paid_at = datetime.now(timezone.utc)
    else:
        pay_status = PaymentStatus.failed
        paid_at = None

    # Record the payment
    payment = Payment(
        id=uuid.uuid4(),
        order_id=order.id,
        paystack_reference=data.get("reference", f"ps_{uuid.uuid4().hex[:12]}"),
        amount_kobo=data.get("amount", order.total_kobo),
        status=pay_status,
        channel=data.get("channel", "card"),
        paid_at=paid_at,
        raw_event=payload,
    )
    db.add(payment)

    incidents_created = []

    if pay_status == PaymentStatus.success:
        # Update order to paid (if still pending)
        if order.status == OrderStatus.pending:
            order.status = OrderStatus.paid

        # Check for duplicate charges: another successful payment already exists for this order
        existing_success = await db.execute(
            select(func.count())
            .select_from(Payment)
            .where(Payment.order_id == order.id, Payment.status == PaymentStatus.success)
        )
        success_count = existing_success.scalar() or 0
        if success_count >= 1:  # this new one makes it at least 2
            incident = Incident(
                id=uuid.uuid4(),
                order_id=order.id,
                incident_type=IncidentType.duplicate_charge,
                status=IncidentStatus.open,
                summary=(
                    f"Duplicate charge detected: order {order.reference} now has "
                    f"{success_count + 1} successful payments."
                ),
            )
            db.add(incident)
            incidents_created.append("duplicate_charge")

    elif pay_status == PaymentStatus.failed:
        # Flag the failed payment so the agent can consider a retry link
        incident = Incident(
            id=uuid.uuid4(),
            order_id=order.id,
            incident_type=IncidentType.payment_failed,
            status=IncidentStatus.open,
            summary=f"Payment failed for order {order.reference} via {data.get('channel', 'unknown')}.",
        )
        db.add(incident)
        incidents_created.append("payment_failed")

    await db.commit()

    return {
        "status": "processed",
        "event": event_type,
        "order": order.reference,
        "incidents_created": incidents_created,
    }
