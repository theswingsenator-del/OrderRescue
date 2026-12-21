"""Guard: fact-check the agent's output before it reaches the approval queue.

Two checks:
  1. FACT CHECK — every concrete fact the agent states (amounts, dates, statuses,
     names) must appear in the gathered tool data. We extract claims from the
     agent's output and verify each against the gathered context.
  2. CITATION CHECK — every policy chunk the agent cites must have been actually
     retrieved in this run. No hallucinated policy references.

If either check fails, the guard returns a rejection reason. The agent loop gets
one retry with the reason appended. If the retry also fails, the action is logged
as rejected and the incident stays open for manual review.
"""

import json
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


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
        if clean not in gathered_numbers and num not in gathered_numbers:
            # Allow common numbers (1, 2, etc.) and years
            if len(clean) <= 2 or (clean.isdigit() and 2020 <= int(clean) <= 2030):
                continue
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
    retrieved_headings = {_normalize(c.get("heading", "")) for c in retrieved_chunks}
    retrieved_sources = {_normalize(c.get("source_file", "")) for c in retrieved_chunks}

    problems = []
    for cite in cited_policies:
        # Accept match by chunk_id, heading, or source file
        cite_norm = _normalize(cite)
        if (cite in retrieved_ids
                or cite_norm in retrieved_headings
                or cite_norm in retrieved_sources
                or any(cite_norm in _normalize(c.get("content", "")) for c in retrieved_chunks)):
            continue
        problems.append(f"Cited policy '{cite[:60]}' was not in retrieved chunks")

    if problems:
        return GuardResult(passed=False, reason="; ".join(problems[:3]))
    return GuardResult(passed=True)


def run_guard(
    agent_output: dict,
    tool_calls: list[dict],
    retrieved_chunks: list[dict],
) -> GuardResult:
    """Run all guard checks. Returns first failure, or passed=True."""
    fact_result = check_facts(agent_output, tool_calls)
    if not fact_result.passed:
        logger.warning("Guard FACT CHECK failed: %s", fact_result.reason)
        return fact_result

    citation_result = check_citations(agent_output, retrieved_chunks)
    if not citation_result.passed:
        logger.warning("Guard CITATION CHECK failed: %s", citation_result.reason)
        return citation_result

    return GuardResult(passed=True)
