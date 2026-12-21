"""Match inbound customer emails to orders.

Strategy (in priority order):
  1. Order reference in the subject or body (e.g. "ORD-0042").
  2. Customer email address matches an order's customer_email.
  3. No match: the message is stored with order_id=None. The agent will see it and
     can ask the customer for the order number.

This runs when a message is ingested (the seed script links them directly; in production
this would run on the inbound email webhook).
"""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order

# Matches order references like ORD-0001, ORD-1234
ORDER_REF_PATTERN = re.compile(r"\bORD-\d{4}\b", re.IGNORECASE)


async def match_email_to_order(
    db: AsyncSession,
    sender_email: str,
    subject: str,
    body: str,
) -> Order | None:
    """Try to find the order this email is about. Returns the Order or None.

    Priority:
      1. An order reference found in the subject or body.
      2. The most recent order placed by this email address.
      3. None — the message is unlinked and the agent handles it.
    """

    # 1. Look for an explicit order reference
    combined_text = f"{subject} {body}"
    refs = ORDER_REF_PATTERN.findall(combined_text)
    for ref in refs:
        result = await db.execute(select(Order).where(Order.reference == ref.upper()))
        order = result.scalar_one_or_none()
        if order:
            return order

    # 2. Match by sender email → most recent order
    if sender_email:
        result = await db.execute(
            select(Order)
            .where(Order.customer_email == sender_email.lower())
            .order_by(Order.created_at.desc())
            .limit(1)
        )
        order = result.scalar_one_or_none()
        if order:
            return order

    # 3. No match
    return None
