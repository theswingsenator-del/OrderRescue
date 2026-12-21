"""Shared test fixtures: in-memory SQLite database with async sessions.

SQLite doesn't support JSONB, UUID, or pgvector. We register type adapters so the
same ORM models work in both Postgres (production) and SQLite (tests).
"""

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import Text, TypeDecorator, event, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, Order, OrderStatus

NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)


class JSONBtoJSON(TypeDecorator):
    """Map Postgres JSONB to SQLite TEXT with JSON serialization."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            return json.dumps(value)
        return None

    def process_result_value(self, value, dialect):
        if value is not None:
            return json.loads(value)
        return None


class UUIDtoString(TypeDecorator):
    """Map Postgres UUID to SQLite TEXT."""
    impl = String(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            return str(value)
        return None

    def process_result_value(self, value, dialect):
        if value is not None:
            return uuid.UUID(value)
        return None


@pytest_asyncio.fixture
async def db():
    """Async SQLite session for unit tests. Tables created fresh per test."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    # Swap Postgres-only types for SQLite-compatible ones at compile time
    @event.listens_for(engine.sync_engine, "connect")
    def _on_connect(dbapi_conn, _):
        pass

    async with engine.begin() as conn:
        def _create(sync_conn):
            # Temporarily swap column types for SQLite
            for table in Base.metadata.sorted_tables:
                if table.name == "policy_chunks":
                    continue  # skip pgvector table
                for col in table.columns:
                    if isinstance(col.type, JSONB):
                        col.type = JSONBtoJSON()
                    elif isinstance(col.type, UUID):
                        col.type = UUIDtoString()
                table.create(sync_conn, checkfirst=True)
        await conn.run_sync(_create)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session

    # Restore original types so other tests or Postgres runs aren't affected
    for table in Base.metadata.sorted_tables:
        if table.name == "policy_chunks":
            continue
        for col in table.columns:
            if isinstance(col.type, JSONBtoJSON):
                col.type = JSONB()
            elif isinstance(col.type, UUIDtoString):
                col.type = UUID(as_uuid=True)

    await engine.dispose()


@pytest_asyncio.fixture
async def sample_order(db: AsyncSession) -> Order:
    """A single paid order, paid 60 hours ago (past the 48h stuck threshold at NOW)."""
    order = Order(
        id=uuid.uuid4(),
        reference="ORD-0042",
        customer_name="Ada Obi",
        customer_email="ada@example.com",
        customer_phone="+2348012345678",
        items=[{"name": "Glow Serum 30ml", "qty": 1, "price_kobo": 850000}],
        total_kobo=850000,
        status=OrderStatus.paid,
        created_at=NOW - timedelta(hours=72),
        updated_at=NOW - timedelta(hours=60),
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)
    return order


@pytest_asyncio.fixture
async def sample_order_pending(db: AsyncSession) -> Order:
    """A pending order (no payment yet)."""
    order = Order(
        id=uuid.uuid4(),
        reference="ORD-0043",
        customer_name="Ben Ola",
        customer_email="ben@example.com",
        items=[{"name": "Lip Balm Set", "qty": 2, "price_kobo": 280000}],
        total_kobo=560000,
        status=OrderStatus.pending,
        created_at=NOW - timedelta(hours=3),
        updated_at=NOW - timedelta(hours=3),
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)
    return order
