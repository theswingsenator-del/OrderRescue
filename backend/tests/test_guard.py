"""Tests for the guard module: fact-checking, citation, action rules, no-policy."""

from app.guard import (
    check_action_rules,
    check_citations,
    check_facts,
    check_no_policy,
    run_guard,
)
from app.models import IncidentType


class TestCheckFacts:
    def test_valid_facts_pass(self):
        tool_calls = [{"output": {"reference": "ORD-0042", "total_kobo": 850000, "customer_name": "Ada Obi"}}]
        agent_output = {
            "action_payload": {
                "draft": "Your order ORD-0042 for 850000 kobo is being looked into.",
                "reason": "Order stuck",
            },
            "cited_facts": ["total_kobo: 850000", "reference: ORD-0042"],
        }
        result = check_facts(agent_output, tool_calls)
        assert result.passed

    def test_invented_number_fails(self):
        tool_calls = [{"output": {"total_kobo": 850000}}]
        agent_output = {
            "action_payload": {"draft": "We will refund 999999 kobo immediately."},
            "cited_facts": [],
        }
        result = check_facts(agent_output, tool_calls)
        assert not result.passed
        assert "999999" in result.reason

    def test_invented_order_ref_fails(self):
        tool_calls = [{"output": {"reference": "ORD-0042"}}]
        agent_output = {
            "action_payload": {"draft": "Regarding your order ORD-9999, we are investigating."},
            "cited_facts": [],
        }
        result = check_facts(agent_output, tool_calls)
        assert not result.passed
        assert "ORD-9999" in result.reason

    def test_empty_gathered_data_passes(self):
        result = check_facts({"action_payload": {"draft": "Hello"}}, [])
        assert result.passed

    def test_small_numbers_allowed(self):
        """Single-digit and two-digit numbers should not trigger false alarms."""
        tool_calls = [{"output": {"total_kobo": 850000}}]
        agent_output = {
            "action_payload": {"draft": "We will follow up in 2 business days."},
            "cited_facts": [],
        }
        result = check_facts(agent_output, tool_calls)
        assert result.passed


class TestCheckCitations:
    def test_valid_citation_by_heading(self):
        chunks = [{"chunk_id": "abc", "heading": "Refund Policy", "source_file": "policies/refunds.md", "content": "Full refund within 7 days."}]
        agent_output = {"cited_policies": ["Refund Policy"]}
        result = check_citations(agent_output, chunks)
        assert result.passed

    def test_valid_citation_by_source_file(self):
        chunks = [{"chunk_id": "abc", "heading": "Refund Policy", "source_file": "policies/refunds.md", "content": "stuff"}]
        agent_output = {"cited_policies": ["policies/refunds.md"]}
        result = check_citations(agent_output, chunks)
        assert result.passed

    def test_valid_citation_by_chunk_id(self):
        chunks = [{"chunk_id": "abc-123", "heading": "Delay Policy", "source_file": "delays.md", "content": "stuff"}]
        agent_output = {"cited_policies": ["abc-123"]}
        result = check_citations(agent_output, chunks)
        assert result.passed

    def test_hallucinated_citation_fails(self):
        chunks = [{"chunk_id": "abc", "heading": "Refund Policy", "source_file": "refunds.md", "content": "stuff"}]
        agent_output = {"cited_policies": ["Free Shipping Policy"]}
        result = check_citations(agent_output, chunks)
        assert not result.passed
        assert "Free Shipping Policy" in result.reason

    def test_no_citations_passes(self):
        result = check_citations({"cited_policies": []}, [])
        assert result.passed

    def test_valid_citation_by_combined_source_and_heading(self):
        """Model sometimes cites as 'source_file | heading' instead of either alone."""
        chunks = [{"chunk_id": "abc", "heading": "Shipping Issues", "source_file": "policies/shipping.md", "content": "stuff"}]
        agent_output = {"cited_policies": ["policies/shipping.md | Shipping Issues"]}
        result = check_citations(agent_output, chunks)
        assert result.passed

    def test_hallucinated_combined_citation_fails(self):
        chunks = [{"chunk_id": "abc", "heading": "Shipping Issues", "source_file": "policies/shipping.md", "content": "stuff"}]
        agent_output = {"cited_policies": ["policies/refunds.md | Refund Eligibility"]}
        result = check_citations(agent_output, chunks)
        assert not result.passed


class TestRunGuard:
    def test_all_good(self):
        tool_calls = [{"output": {"reference": "ORD-0042", "total_kobo": 850000}}]
        chunks = [{"chunk_id": "c1", "heading": "Refund Policy", "source_file": "refunds.md", "content": "7 day refund"}]
        agent_output = {
            "action_payload": {"draft": "Your order ORD-0042 for 850000 kobo."},
            "cited_facts": ["reference: ORD-0042"],
            "cited_policies": ["Refund Policy"],
        }
        result = run_guard(agent_output, tool_calls, chunks)
        assert result.passed

    def test_bad_fact_stops_before_citation(self):
        tool_calls = [{"output": {"total_kobo": 850000}}]
        chunks = [{"chunk_id": "c1", "heading": "Refund Policy", "source_file": "r.md", "content": "stuff"}]
        agent_output = {
            "action_payload": {"draft": "We refund 999999 kobo."},
            "cited_facts": [],
            "cited_policies": ["Nonexistent Policy"],
        }
        result = run_guard(agent_output, tool_calls, chunks)
        assert not result.passed
        assert "999999" in result.reason  # fact check fails first


class TestCheckNoPolicy:
    def test_no_chunks_allows_open_ticket(self):
        result = check_no_policy({"action": "open_ticket"}, [])
        assert result.passed

    def test_no_chunks_allows_no_action(self):
        result = check_no_policy({"action": "no_action"}, [])
        assert result.passed

    def test_no_chunks_blocks_draft_message(self):
        result = check_no_policy({"action": "draft_customer_message"}, [])
        assert not result.passed
        assert "No policy chunks" in result.reason

    def test_no_chunks_blocks_refund(self):
        result = check_no_policy({"action": "flag_refund_for_review"}, [])
        assert not result.passed

    def test_with_chunks_allows_anything(self):
        chunks = [{"chunk_id": "c1", "heading": "h", "source_file": "f", "content": "c"}]
        result = check_no_policy({"action": "flag_refund_for_review"}, chunks)
        assert result.passed


class TestCheckActionRules:
    def test_customer_inquiry_allows_draft(self):
        result = check_action_rules({"action": "draft_customer_message"}, IncidentType.customer_inquiry)
        assert result.passed

    def test_customer_inquiry_blocks_refund(self):
        result = check_action_rules({"action": "flag_refund_for_review"}, IncidentType.customer_inquiry)
        assert not result.passed
        assert "not allowed" in result.reason

    def test_duplicate_charge_allows_refund(self):
        result = check_action_rules({"action": "flag_refund_for_review"}, IncidentType.duplicate_charge)
        assert result.passed

    def test_stuck_order_blocks_refund(self):
        result = check_action_rules({"action": "flag_refund_for_review"}, IncidentType.stuck_order)
        assert not result.passed

    def test_payment_failed_allows_retry_link(self):
        result = check_action_rules({"action": "retry_payment_link_draft"}, IncidentType.payment_failed)
        assert result.passed

    def test_unknown_action_fails(self):
        result = check_action_rules({"action": "hack_the_planet"}, IncidentType.stuck_order)
        assert not result.passed
        assert "Unknown action" in result.reason
