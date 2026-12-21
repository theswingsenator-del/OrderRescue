"""Tests for email-to-order matching."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.email_matcher import match_email_to_order
from app.models import Order, OrderStatus

NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)


class TestEmailMatcher:
    @pytest.mark.asyncio
    async def test_match_by_reference_in_body(self, db: AsyncSession, sample_order: Order):
        """An order reference in the body matches the order."""
        order = await match_email_to_order(
            db,
            sender_email="random@example.com",
            subject="Help needed",
            body=f"Hi, my order {sample_order.reference} hasn't arrived.",
        )
        assert order is not None
        assert order.id == sample_order.id

    @pytest.mark.asyncio
    async def test_match_by_reference_in_subject(self, db: AsyncSession, sample_order: Order):
        """An order reference in the subject matches."""
        order = await match_email_to_order(
            db,
            sender_email="random@example.com",
            subject=f"Re: {sample_order.reference} delivery",
            body="Please check.",
        )
        assert order is not None
        assert order.id == sample_order.id

    @pytest.mark.asyncio
    async def test_match_by_email_fallback(self, db: AsyncSession, sample_order: Order):
        """When no reference is found, match by sender email → most recent order."""
        order = await match_email_to_order(
            db,
            sender_email=sample_order.customer_email,
            subject="Where is my order?",
            body="I ordered something last week.",
        )
        assert order is not None
        assert order.id == sample_order.id

    @pytest.mark.asyncio
    async def test_no_match_returns_none(self, db: AsyncSession):
        """Unknown email and no reference → None."""
        order = await match_email_to_order(
            db,
            sender_email="nobody@nowhere.com",
            subject="Random question",
            body="Do you ship internationally?",
        )
        assert order is None

    @pytest.mark.asyncio
    async def test_reference_match_wins_over_email(self, db: AsyncSession):
        """If the body has a reference for order A but sender email matches order B,
        the reference match should win."""
        order_a = Order(
            id=uuid.uuid4(), reference="ORD-0901",
            customer_name="A Person", customer_email="a@example.com",
            items=[], total_kobo=100000, status=OrderStatus.paid,
            created_at=NOW - timedelta(hours=10),
            updated_at=NOW - timedelta(hours=10),
        )
        order_b = Order(
            id=uuid.uuid4(), reference="ORD-0902",
            customer_name="B Person", customer_email="b@example.com",
            items=[], total_kobo=200000, status=OrderStatus.paid,
            created_at=NOW - timedelta(hours=5),
            updated_at=NOW - timedelta(hours=5),
        )
        db.add(order_a)
        db.add(order_b)
        await db.commit()

        # Sender is B but body mentions A's reference
        result = await match_email_to_order(
            db,
            sender_email="b@example.com",
            subject="Help",
            body="My order ORD-0901 is late.",
        )
        assert result is not None
        assert result.id == order_a.id
