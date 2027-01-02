"""Provider-agnostic LLM wrapper.

Supports OpenAI and Google Gemini. Falls back to the other provider on failure.
Tracks cost and tokens per call.

Usage:
    response = await llm_call(messages, max_tokens=1000)
    # response.text, response.input_tokens, response.output_tokens, response.cost_usd
"""

import json
import logging
from dataclasses import dataclass, field

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# ── Pricing (per 1M tokens) ────────────────────────────────────────────────

PRICING = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-flash-lite": {"input": 0.075, "output": 0.30},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
}


@dataclass
class LLMResponse:
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model: str = ""
    provider: str = ""
    raw: dict = field(default_factory=dict)


def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = PRICING.get(model, {"input": 1.0, "output": 3.0})
    return (input_tokens * prices["input"] + output_tokens * prices["output"]) / 1_000_000


# ── OpenAI ──────────────────────────────────────────────────────────────────


async def _call_openai(messages: list[dict], model: str, max_tokens: int) -> LLMResponse:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0.2}

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    usage = data.get("usage", {})
    inp = usage.get("prompt_tokens", 0)
    out = usage.get("completion_tokens", 0)
    text = data["choices"][0]["message"]["content"]

    return LLMResponse(
        text=text,
        input_tokens=inp,
        output_tokens=out,
        cost_usd=_estimate_cost(model, inp, out),
        model=model,
        provider="openai",
        raw=data,
    )


# ── Gemini ──────────────────────────────────────────────────────────────────


async def _call_gemini(messages: list[dict], model: str, max_tokens: int) -> LLMResponse:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    params = {"key": settings.gemini_api_key}

    # Convert OpenAI-style messages to Gemini format
    contents = []
    system_text = ""
    for msg in messages:
        role = msg["role"]
        if role == "system":
            system_text += msg["content"] + "\n"
        else:
            gemini_role = "user" if role == "user" else "model"
            contents.append({"role": gemini_role, "parts": [{"text": msg["content"]}]})

    payload = {
        "contents": contents,
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2},
    }
    if system_text:
        payload["systemInstruction"] = {"parts": [{"text": system_text.strip()}]}

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, params=params, json=payload)
        resp.raise_for_status()
        data = resp.json()

    text = data["candidates"][0]["content"]["parts"][0]["text"]
    usage = data.get("usageMetadata", {})
    inp = usage.get("promptTokenCount", 0)
    out = usage.get("candidatesTokenCount", 0)

    return LLMResponse(
        text=text,
        input_tokens=inp,
        output_tokens=out,
        cost_usd=_estimate_cost(model, inp, out),
        model=model,
        provider="gemini",
        raw=data,
    )


# ── Embedding (Gemini only — fixed provider) ────────────────────────────────

EMBEDDING_MODEL = "models/gemini-embedding-001"
EMBEDDING_DIM = 768


async def get_embedding(text: str, model: str = EMBEDDING_MODEL) -> list[float]:
    """Get a 768-dim embedding. Always uses Gemini regardless of chat provider."""
    url = f"https://generativelanguage.googleapis.com/v1beta/{model}:embedContent"
    headers = {"Content-Type": "application/json"}
    params = {"key": settings.gemini_api_key}
    payload = {
        "model": model,
        "content": {"parts": [{"text": text}]},
        "outputDimensionality": EMBEDDING_DIM,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(url, headers=headers, params=params, json=payload)
        resp.raise_for_status()
        return resp.json()["embedding"]["values"]


# ── Main call with fallback ─────────────────────────────────────────────────

PROVIDERS = {
    "openai": {"call": _call_openai, "default_model": "gpt-4o-mini", "key": "openai_api_key"},
    "gemini": {"call": _call_gemini, "default_model": "gemini-2.5-flash", "key": "gemini_api_key"},
}

FALLBACK_ORDER = {"openai": "gemini", "gemini": "openai"}


async def llm_call(
    messages: list[dict],
    max_tokens: int | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> LLMResponse:
    """Call the configured LLM. Falls back to the other provider on failure.

    Returns LLMResponse with text, tokens, cost. Raises if both providers fail.
    """
    prov = provider or settings.llm_provider
    mdl = model or settings.llm_model
    mtok = max_tokens or settings.llm_max_tokens

    # Check cost limit is not set to zero (disabled)
    primary = PROVIDERS.get(prov)
    if not primary:
        raise ValueError(f"Unknown provider: {prov}")

    try:
        return await primary["call"](messages, mdl, mtok)
    except Exception as e:
        logger.warning("Primary LLM (%s/%s) failed: %s. Trying fallback.", prov, mdl, e)
        primary_error = e

    fallback_prov = FALLBACK_ORDER.get(prov)
    if not fallback_prov:
        raise primary_error
    fb = PROVIDERS[fallback_prov]
    fb_model = fb["default_model"]

    if not getattr(settings, fb["key"]):
        logger.error("Fallback LLM (%s) has no API key configured. Not retrying.", fallback_prov)
        raise primary_error

    try:
        return await fb["call"](messages, fb_model, mtok)
    except Exception as e2:
        logger.error("Fallback LLM (%s/%s) also failed: %s", fallback_prov, fb_model, e2)
        raise


async def llm_json_call(messages: list[dict], **kwargs) -> tuple[dict, LLMResponse]:
    """Call LLM and parse the response as JSON. Adds instruction to respond in JSON."""
    messages = list(messages)
    if messages and messages[0]["role"] == "system":
        messages[0] = {**messages[0], "content": messages[0]["content"] + "\n\nRespond ONLY with valid JSON. No markdown fences, no explanation."}
    resp = await llm_call(messages, **kwargs)
    text = resp.text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    parsed = json.loads(text)
    return parsed, resp
