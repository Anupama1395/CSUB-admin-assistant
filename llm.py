# llm.py
#
# Grounded answer generation with Claude Opus 4.8.
#
# Provider-agnostic: talks to either Anthropic's API directly or Claude on
# Amazon Bedrock (same Messages shape), selected by the LLM_PROVIDER env var.
#
# Design goals:
#   - Opt-in: nothing calls the LLM unless USE_LLM is truthy, so there are no
#     surprise API costs and the app's default behavior is unchanged.
#   - Fail safe: any misconfiguration or API error raises LLMError, which
#     rag.build_answer catches and falls back to the existing answers.
#   - Grounded: the model is instructed to answer ONLY from retrieved sources
#     and cite them, reducing hallucination on hiring policy.

import os


class LLMError(RuntimeError):
    """Raised when the LLM is unavailable or a generation call fails."""


# ---------------------------------------------------------------------------
# Configuration (all via environment / .env)
# ---------------------------------------------------------------------------

def _provider() -> str:
    return os.getenv("LLM_PROVIDER", "anthropic").strip().lower()


def _model_id() -> str:
    if os.getenv("LLM_MODEL"):
        return os.getenv("LLM_MODEL").strip()
    # Sensible defaults per provider.
    if _provider() == "bedrock":
        return "us.anthropic.claude-opus-4-8"      # cross-region inference profile
    return "claude-opus-4-8"                        # Anthropic API model id


def _truthy(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def llm_enabled() -> bool:
    """True only when the operator has explicitly opted in via USE_LLM."""
    return _truthy(os.getenv("USE_LLM", ""))


def _is_configured(provider: str) -> bool:
    """Best-effort check that credentials for the provider are present."""
    if provider == "anthropic":
        return bool(os.getenv("ANTHROPIC_API_KEY"))
    if provider == "bedrock":
        return bool(
            os.getenv("AWS_ACCESS_KEY_ID")
            or os.getenv("AWS_PROFILE")
            or os.getenv("AWS_ROLE_ARN")
            or os.path.exists(os.path.expanduser("~/.aws/credentials"))
        )
    return False


def _pretty_model(model_id: str) -> str:
    """Human-friendly label from a model id or inference profile."""
    base = model_id.split(".")[-1]  # strip bedrock 'us.anthropic.' prefix
    if "opus-4-8" in base:
        return "Claude Opus 4.8"
    return base


def llm_status() -> dict:
    """Report the current answer-engine configuration for the admin UI."""
    provider = _provider()
    model = _model_id()
    enabled = llm_enabled()
    configured = _is_configured(provider)
    return {
        "enabled": enabled,
        "provider": provider,
        "model": model,
        "model_label": _pretty_model(model),
        "configured": configured,
        # 'active' means answers will actually be LLM-generated.
        "active": enabled and configured,
    }


MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "700"))
TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0"))


SYSTEM_PROMPT = (
    "You are the NSME Student Hiring Assistant. Answer the user's question using "
    "ONLY the numbered sources provided. Follow these rules strictly:\n"
    "- Base every claim on the sources. Do not use outside knowledge.\n"
    "- If the sources do not contain enough information to answer, say so plainly "
    "and suggest contacting the appropriate office. Do not guess.\n"
    "- Never invent policy details, form numbers, dollar amounts, hour limits, or dates. "
    "If a specific value is not in the sources, say it is not specified.\n"
    "- Cite the sources you used inline as [1], [2], matching the numbered context.\n"
    "- Be concise and clear. Use short paragraphs or bullet points."
)


# ---------------------------------------------------------------------------
# Prompt building
# ---------------------------------------------------------------------------

def _build_context(results) -> str:
    blocks = []
    for i, r in enumerate(results[:5], start=1):
        page = r.get("page_number")
        loc = f", p.{page}" if page not in (None, "", "N/A") else ""
        blocks.append(
            f"[{i}] Source: {r.get('document_name', 'Unknown')}{loc}\n{r.get('text', '')}"
        )
    return "\n\n".join(blocks)


def _build_transcript(history, max_turns=6) -> str:
    """Render recent conversation turns as a short transcript for context."""
    if not history:
        return ""
    recent = history[-max_turns:]
    lines = []
    for turn in recent:
        role = "User" if turn.get("role") == "user" else "Assistant"
        text = " ".join(str(turn.get("content", "")).split())[:500]
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)


def _build_user_message(question, results, history=None) -> str:
    parts = []
    transcript = _build_transcript(history)
    if transcript:
        parts.append(
            "Conversation so far (for context; the current question may refer to it):\n"
            f"{transcript}"
        )
    parts.append(f"Sources:\n{_build_context(results)}")
    parts.append(
        f"Current question: {question}\n\n"
        "Answer the current question using only the sources above, with inline [n] citations."
    )
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

def _generate_anthropic(system, user_message) -> str:
    try:
        import anthropic
    except Exception as e:  # noqa: BLE001
        raise LLMError("anthropic SDK not installed. Run: pip install anthropic") from e

    if not os.getenv("ANTHROPIC_API_KEY"):
        raise LLMError("ANTHROPIC_API_KEY is not set.")

    try:
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=_model_id(),
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        parts = [block.text for block in resp.content if getattr(block, "type", None) == "text"]
        text = "".join(parts).strip()
        if not text:
            raise LLMError("Empty response from Anthropic API.")
        return text
    except LLMError:
        raise
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Anthropic API call failed: {e}") from e


def _generate_bedrock(system, user_message) -> str:
    try:
        from aws import get_client
        client = get_client("bedrock-runtime")
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Could not create Bedrock client (boto3/AWS): {e}") from e

    try:
        resp = client.converse(
            modelId=_model_id(),
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user_message}]}],
            inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": TEMPERATURE},
        )
        text = resp["output"]["message"]["content"][0]["text"].strip()
        if not text:
            raise LLMError("Empty response from Bedrock.")
        return text
    except LLMError:
        raise
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Bedrock call failed: {e}") from e


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _generate(system, user_message) -> str:
    """Dispatch a single generation call to the configured provider."""
    provider = _provider()
    if provider == "anthropic":
        return _generate_anthropic(system, user_message)
    if provider == "bedrock":
        return _generate_bedrock(system, user_message)
    raise LLMError(f"Unknown LLM_PROVIDER: {provider!r} (use 'anthropic' or 'bedrock').")


def generate_answer(question, results, history=None) -> str:
    """Generate a grounded answer from retrieved sources, optionally using the
    recent conversation for context. Raises LLMError on any configuration or
    API problem so callers can fall back safely."""
    if not results:
        raise LLMError("No sources to ground the answer.")

    user_message = _build_user_message(question, results, history=history)
    return _generate(SYSTEM_PROMPT, user_message)


REWRITE_SYSTEM = (
    "You rewrite a user's latest message into a single standalone question for a "
    "document search system about student hiring. Use the conversation to resolve "
    "references like 'it', 'they', 'that form', or 'what about X'. Return ONLY the "
    "rewritten question, with no preamble. If the message is already standalone, "
    "return it unchanged."
)


def rewrite_query(question, history=None) -> str:
    """Turn a follow-up into a standalone search query using conversation context.

    Returns the original question unchanged if the LLM is not active, if there
    is no prior context, or if the rewrite call fails. This keeps retrieval
    working for follow-ups like "what about foundation hires?" without ever
    breaking the default (LLM-off) behavior.
    """
    transcript = _build_transcript(history)
    if not transcript or not llm_enabled():
        return question

    user_message = (
        f"Conversation so far:\n{transcript}\n\n"
        f"Latest message: {question}\n\n"
        "Rewrite the latest message as a standalone question."
    )
    try:
        rewritten = _generate(REWRITE_SYSTEM, user_message).strip()
    except LLMError:
        return question

    # Guard against odd output (empty, or a model that over-explains).
    if not rewritten or len(rewritten) > 300:
        return question
    return rewritten
