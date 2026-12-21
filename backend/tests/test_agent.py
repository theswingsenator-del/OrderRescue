"""Integration test: one full agent run with a mocked LLM."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import run_agent
from app.models import (
    ActionType,
    AgentRun,
    ApprovalQueueItem,
    ApprovalStatus,
    Incident,
    IncidentStatus,
    IncidentType,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
)

NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)

MOCK_LLM_RESPONSE = json.dumps({
    "action": "draft_customer_message",
    "action_payload": {
        "draft": "Hi Ada, your order ORD-0042 for 850000 kobo is being investigated. We apologize for the delay.",
        "reason": "Order paid 60 hours ago but not yet shipped.",
    },
    "cited_facts": ["total_kobo: 850000", "status: paid", "reference: ORD-0042"],
    "cited_policies": [],
    "confidence": "high",
    "reasoning": "Order is paid but stuck. Customer needs reassurance.",
})


@pytest.fixture
def mock_llm():
    """Mock both the LLM call and embedding (no API keys needed)."""
    from app.llm import LLMResponse

    response = LLMResponse(
        text=MOCK_LLM_RESPONSE,
        input_tokens=500,
        output_tokens=200,
        cost_usd=0.0002,
        model="gpt-4o-mini",
        provider="openai",
    )
    with patch("app.agent.llm_json_call", new_callable=AsyncMock) as mock_call, \
         patch("app.rag.get_embedding", new_callable=AsyncMock) as mock_embed:
        mock_call.return_value = (json.loads(MOCK_LLM_RESPONSE), response)
        mock_embed.side_effect = Exception("No API key in tests")
        yield mock_call, mock_embed


class TestAgentRun:
    @pytest.mark.asyncio
    async def test_full_run_stuck_order(self, db: AsyncSession, sample_order: Order, mock_llm):
        """Full loop: incident → gather → decide → guard → approval queue."""
        # Create incident
        incident = Incident(
            id=uuid.uuid4(),
            order_id=sample_order.id,
            incident_type=IncidentType.stuck_order,
            status=IncidentStatus.open,
        )
        db.add(incident)

        # Add a payment so gather has data
        payment = Payment(
            id=uuid.uuid4(),
            order_id=sample_order.id,
            paystack_reference="PAY-TEST-001",
            amount_kobo=850000,
            status=PaymentStatus.success,
            paid_at=NOW - timedelta(hours=60),
            created_at=NOW - timedelta(hours=60),
        )
        db.add(payment)
        await db.commit()

        # Run agent
        run = await run_agent(db, incident.id)

        # Verify trace
        assert run.incident_id == incident.id
        assert run.action == ActionType.draft_customer_message
        assert run.guard_passed is True
        assert run.cost_usd > 0
        assert run.input_tokens > 0
        assert len(run.tool_calls) >= 2  # get_order + get_payments at minimum

        # Verify approval was queued
        result = await db.execute(
            select(ApprovalQueueItem).where(ApprovalQueueItem.incident_id == incident.id)
        )
        approval = result.scalar_one_or_none()
        assert approval is not None
        assert approval.status == ApprovalStatus.pending
        assert "ORD-0042" in approval.draft

        # Verify incident status updated
        await db.refresh(incident)
        assert incident.status == IncidentStatus.awaiting_approval

    @pytest.mark.asyncio
    async def test_guard_rejection_triggers_retry(self, db: AsyncSession, sample_order: Order):
        """When the guard rejects, the agent retries once."""
        from app.llm import LLMResponse

        bad_response = {
            "action": "flag_refund_for_review",
            "action_payload": {"draft": "Refund 999999 kobo", "amount_kobo": 999999, "reason": "test"},
            "cited_facts": [],
            "cited_policies": [],
            "confidence": "high",
            "reasoning": "test",
        }
        good_response = json.loads(MOCK_LLM_RESPONSE)

        call_count = 0

        async def side_effect(messages, **kwargs):
            nonlocal call_count
            call_count += 1
            resp = LLMResponse(text="", input_tokens=100, output_tokens=50, cost_usd=0.0001, model="gpt-4o-mini", provider="openai")
            if call_count == 1:
                return bad_response, resp
            return good_response, resp

        incident = Incident(
            id=uuid.uuid4(),
            order_id=sample_order.id,
            incident_type=IncidentType.stuck_order,
            status=IncidentStatus.open,
        )
        db.add(incident)

        payment = Payment(
            id=uuid.uuid4(),
            order_id=sample_order.id,
            paystack_reference="PAY-TEST-002",
            amount_kobo=850000,
            status=PaymentStatus.success,
            paid_at=NOW - timedelta(hours=60),
            created_at=NOW - timedelta(hours=60),
        )
        db.add(payment)
        await db.commit()

        with patch("app.agent.llm_json_call", new_callable=AsyncMock, side_effect=side_effect), \
             patch("app.rag.get_embedding", new_callable=AsyncMock, side_effect=Exception("No key")):
            run = await run_agent(db, incident.id)

        assert run.is_retry is True
        assert call_count == 2
        assert run.guard_passed is True  # second attempt passes
