"""Tests for the scheduled checker: stuck orders, dedupe, and time injection."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.checker import check_stuck_orders
from app.models import Incident, IncidentStatus, IncidentType, Order, OrderStatus

NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)


class TestStuckOrderChecker:
    @pytest.mark.asyncio
    async def test_paid_order_over_48h_flagged(self, db: AsyncSession, sample_order: Order):
        """An order paid 60 hours ago should be flagged as stuck."""
        # sample_order was updated_at = NOW - 60h, so with now=NOW it's past 48h
        result = await check_stuck_orders(db, now=NOW)
        assert sample_order.reference in result

    @pytest.mark.asyncio
    async def test_paid_order_under_48h_not_flagged(self, db: AsyncSession):
        """An order paid 24 hours ago should NOT be flagged."""
        order = Order(
            id=uuid.uuid4(),
            reference="ORD-FRESH-001",
            customer_name="Fresh Buyer",
            customer_email="fresh@example.com",
            items=[{"name": "Serum", "qty": 1, "price_kobo": 500000}],
            total_kobo=500000,
            status=OrderStatus.paid,
            created_at=NOW - timedelta(hours=30),
            updated_at=NOW - timedelta(hours=24),  # only 24h ago
        )
        db.add(order)
        await db.commit()

        result = await check_stuck_orders(db, now=NOW)
        assert "ORD-FRESH-001" not in result

    @pytest.mark.asyncio
    async def test_shipped_order_not_flagged(self, db: AsyncSession):
        """A shipped order should never be flagged as stuck, even if old."""
        order = Order(
            id=uuid.uuid4(),
            reference="ORD-SHIPPED-001",
            customer_name="Shipped Buyer",
            customer_email="shipped@example.com",
            items=[{"name": "Cream", "qty": 1, "price_kobo": 300000}],
            total_kobo=300000,
            status=OrderStatus.shipped,
            created_at=NOW - timedelta(hours=100),
            updated_at=NOW - timedelta(hours=100),
        )
        db.add(order)
        await db.commit()

        result = await check_stuck_orders(db, now=NOW)
        assert "ORD-SHIPPED-001" not in result

    @pytest.mark.asyncio
    async def test_dedupe_no_second_incident(self, db: AsyncSession, sample_order: Order):
        """Running the checker twice must not create a duplicate incident."""
        # First run
        result1 = await check_stuck_orders(db, now=NOW)
        assert sample_order.reference in result1

        # Second run — same order, same type → should skip
        result2 = await check_stuck_orders(db, now=NOW)
        assert sample_order.reference not in result2

        # Verify only one incident exists
        incidents = await db.execute(
            select(Incident).where(
                Incident.order_id == sample_order.id,
                Incident.incident_type == IncidentType.stuck_order,
            )
        )
        assert len(incidents.scalars().all()) == 1

    @pytest.mark.asyncio
    async def test_time_boundary_exactly_48h(self, db: AsyncSession):
        """An order paid exactly 48 hours ago should be flagged (<=, not <)."""
        order = Order(
            id=uuid.uuid4(),
            reference="ORD-BOUNDARY-001",
            customer_name="Edge Case",
            customer_email="edge@example.com",
            items=[{"name": "Mask", "qty": 1, "price_kobo": 1200000}],
            total_kobo=1200000,
            status=OrderStatus.paid,
            created_at=NOW - timedelta(hours=50),
            updated_at=NOW - timedelta(hours=48),  # exactly 48h
        )
        db.add(order)
        await db.commit()

        result = await check_stuck_orders(db, now=NOW)
        assert "ORD-BOUNDARY-001" in result
