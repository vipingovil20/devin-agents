"""
utils/llm_client.py
Thin wrapper around Anthropic Claude API used by all agents.
"""

from __future__ import annotations
import json
import anthropic
from config.settings import config
from utils.logger import get_logger

logger = get_logger("LLMClient")
_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


def ask_llm(
    system_prompt: str,
    user_prompt: str,
    expect_json: bool = False,
    max_tokens: int | None = None,
) -> str | dict:
    """
    Send a prompt to Claude and return the text (or parsed JSON if expect_json=True).
    """
    client = _get_client()
    max_tok = max_tokens or config.LLM_MAX_TOKENS

    logger.debug("LLM call | system=%d chars | user=%d chars", len(system_prompt), len(user_prompt))

    message = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=max_tok,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    raw = message.content[0].text.strip()
    logger.debug("LLM response | %d chars", len(raw))

    if expect_json:
        # Strip markdown fences if present
        clean = raw
        if clean.startswith("```"):
            clean = clean.split("```")[1]
            if clean.startswith("json"):
                clean = clean[4:]
        clean = clean.strip().rstrip("```").strip()
        try:
            return json.loads(clean)
        except json.JSONDecodeError as e:
            logger.error("JSON parse error: %s | raw=%s", e, raw[:300])
            raise

    return raw
