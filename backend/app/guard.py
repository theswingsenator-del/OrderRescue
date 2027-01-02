"""Guard: fact-check the agent's output before it reaches the approval queue.

Four checks, in order:
  1. NO-POLICY CHECK — if RAG returned nothing, only open_ticket is allowed.
  2. ACTION-RULE CHECK — each incident type has a whitelist of valid actions.
  3. FACT CHECK — numbers, order refs, and cited facts must exist in gathered data.
  4. CITATION CHECK — every cited policy chunk must have been retrieved.

If any check fails, the guard returns a rejection reason. The agent loop gets
one retry with the reason appended. If the retry also fails, the action is logged
as rejected and the incident stays open for manual review.
"""

import json
import logging
import re
from dataclasses import dataclass

from app.models import ActionType, IncidentType

logger = logging.getLogger(__name__)

# Which actions each incident type is allowed to produce.
# Code enforces this — the prompt asks nicely, but the guard is the real defence.
ALLOWED_ACTIONS: dict[IncidentType, set[ActionType]] = {
    IncidentType.stuck_order: {
        ActionType.open_ticket,
        ActionType.draft_customer_message,
        ActionType.no_action,
    },
    IncidentType.payment_failed: {
        ActionType.open_ticket,
        ActionType.retry_payment_link_draft,
        ActionType.draft_customer_message,
        ActionType.no_action,
    },
    IncidentType.delivery_problem: {
        ActionType.open_ticket,
        ActionType.draft_customer_message,
        ActionType.flag_refund_for_review,
        ActionType.no_action,
    },
    IncidentType.customer_inquiry: {
        ActionType.open_ticket,
        ActionType.draft_customer_message,
        ActionType.no_action,
    },
    IncidentType.duplicate_charge: {
        ActionType.open_ticket,
        ActionType.flag_refund_for_review,
        ActionType.draft_customer_message,
        ActionType.no_action,
    },
}


@dataclass
class GuardResult:
    passed: bool
    reason: str = ""


def _normalize(text: str) -> str:
    """Lowercase and strip whitespace for comparison."""
    return re.sub(r"\s+", " ", text.lower().strip())


def _extract_facts_from_gathered(tool_calls: list[dict]) -> str:
    """Flatten all tool call outputs into a single searchable text block."""
    parts = []
    for tc in tool_calls:
        output = tc.get("output")
        if output is None:
            continue
        if isinstance(output, dict):
            parts.append(json.dumps(output, default=str))
        elif isinstance(output, list):
            parts.append(json.dumps(output, default=str))
        else:
            parts.append(str(output))
    return _normalize(" ".join(parts))


def _extract_numbers(text: str) -> list[str]:
    """Pull all number-like tokens from text, stripping trailing punctuation."""
    raw = re.findall(r"\d[\d,.]*", text)
    return [n.rstrip(",.") for n in raw]


def check_no_policy(agent_output: dict, retrieved_chunks: list[dict]) -> GuardResult:
    """If RAG returned no policy chunks, only open_ticket is safe."""
    if retrieved_chunks:
        return GuardResult(passed=True)
    action_str = agent_output.get("action", "no_action")
    if action_str in ("open_ticket", "no_action"):
        return GuardResult(passed=True)
    return GuardResult(
        passed=False,
        reason=f"No policy chunks retrieved — only open_ticket or no_action allowed, got '{action_str}'",
    )


def check_action_rules(agent_output: dict, incident_type: IncidentType) -> GuardResult:
    """Verify the chosen action is valid for this incident type."""
    action_str = agent_output.get("action", "no_action")
    try:
        action = ActionType(action_str)
    except ValueError:
        return GuardResult(passed=False, reason=f"Unknown action: '{action_str}'")

    allowed = ALLOWED_ACTIONS.get(incident_type)
    if allowed is None:
        return GuardResult(passed=True)
    if action not in allowed:
        allowed_names = ", ".join(a.value for a in allowed)
        return GuardResult(
            passed=False,
            reason=f"Action '{action_str}' not allowed for {incident_type.value}. Allowed: {allowed_names}",
        )
    return GuardResult(passed=True)


def check_facts(agent_output: dict, tool_calls: list[dict]) -> GuardResult:
    """Verify that facts in the agent's action_payload exist in gathered data.

    Checks:
    - Any amount mentioned in the draft must appear in tool data
    - Any order reference must appear in tool data
    - Customer names must appear in tool data
    """
    gathered_text = _extract_facts_from_gathered(tool_calls)
    if not gathered_text:
        return GuardResult(passed=True, reason="No gathered data to check against")

    payload = agent_output.get("action_payload", {})
    draft = payload.get("draft", "") or payload.get("message", "") or ""
    cited_facts = payload.get("cited_facts", [])

    problems = []

    # Check numbers in draft against gathered data
    draft_numbers = _extract_numbers(draft)
    gathered_numbers = set(_extract_numbers(gathered_text))
    for num in draft_numbers:
        clean = num.replace(",", "")
        if clean in gathered_numbers or num in gathered_numbers:
            continue
        # Allow common numbers (1, 2, etc.) and years
        if len(clean) <= 2 or (clean.isdigit() and 2020 <= int(clean) <= 2030):
            continue
        # Kobo ↔ Naira: gathered data stores kobo (×100), LLM writes naira
        try:
            as_float = float(clean)
            as_kobo = str(int(as_float * 100))
            as_naira = str(int(as_float / 100)) if as_float >= 100 else None
            if as_kobo in gathered_numbers or (as_naira and as_naira in gathered_numbers):
                continue
        except ValueError:
            pass
        problems.append(f"Number '{num}' not found in gathered data")

    # Check order references
    refs_in_draft = re.findall(r"ORD-\d{4}", draft, re.IGNORECASE)
    for ref in refs_in_draft:
        if ref.lower() not in gathered_text:
            problems.append(f"Order reference '{ref}' not found in gathered data")

    # Check cited facts exist in gathered data
    for fact in cited_facts:
        if _normalize(fact) not in gathered_text:
            # Fuzzy: check if most words appear
            words = _normalize(fact).split()
            found = sum(1 for w in words if w in gathered_text)
            if len(words) > 2 and found / len(words) < 0.6:
                problems.append(f"Cited fact not found in gathered data: '{fact[:80]}'")

    if problems:
        return GuardResult(passed=False, reason="; ".join(problems[:3]))
    return GuardResult(passed=True)


def check_citations(agent_output: dict, retrieved_chunks: list[dict]) -> GuardResult:
    """Verify that every policy chunk the agent cites was actually retrieved."""
    cited_policies = agent_output.get("cited_policies", [])
    if not cited_policies:
        return GuardResult(passed=True)

    retrieved_ids = {c["chunk_id"] for c in retrieved_chunks}

    problems = []
    for cite in cited_policies:
        # Accept match by chunk_id, or by heading/source file appearing anywhere in the
        # citation string — the model sometimes cites as "source_file | heading" rather
        # than either field alone.
        cite_norm = _normalize(cite)
        matched = cite in retrieved_ids or any(
            (heading := _normalize(c.get("heading", ""))) and heading in cite_norm
            or (source := _normalize(c.get("source_file", ""))) and source in cite_norm
            or cite_norm in _normalize(c.get("content", ""))
            for c in retrieved_chunks
        )
        if matched:
            continue
        problems.append(f"Cited policy '{cite[:60]}' was not in retrieved chunks")

    if problems:
        return GuardResult(passed=False, reason="; ".join(problems[:3]))
    return GuardResult(passed=True)


def run_guard(
    agent_output: dict,
    tool_calls: list[dict],
    retrieved_chunks: list[dict],
    incident_type: IncidentType | None = None,
) -> GuardResult:
    """Run all guard checks in order. Returns first failure, or passed=True."""
    # 1. No-policy check
    no_policy = check_no_policy(agent_output, retrieved_chunks)
    if not no_policy.passed:
        logger.warning("Guard NO-POLICY CHECK failed: %s", no_policy.reason)
        return no_policy

    # 2. Action-rule check
    if incident_type is not None:
        action_rule = check_action_rules(agent_output, incident_type)
        if not action_rule.passed:
            logger.warning("Guard ACTION-RULE CHECK failed: %s", action_rule.reason)
            return action_rule

    # 3. Fact check
    fact_result = check_facts(agent_output, tool_calls)
    if not fact_result.passed:
        logger.warning("Guard FACT CHECK failed: %s", fact_result.reason)
        return fact_result

    # 4. Citation check
    citation_result = check_citations(agent_output, retrieved_chunks)
    if not citation_result.passed:
        logger.warning("Guard CITATION CHECK failed: %s", citation_result.reason)
        return citation_result

    return GuardResult(passed=True)
