"""LLM wrapper: OpenAI for both reasoning and embeddings."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

import openai

from app.config import settings

logger = logging.getLogger(__name__)

_client: openai.OpenAI | None = None


def get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        _client = openai.OpenAI(api_key=settings.openai_api_key)
    return _client


# ── Chat Completions ──

def call_llm(
    prompt: str,
    system: str = "You are a legal document analyst.",
    model: str = "gpt-4o",
    max_tokens: int = 4096,
    retries: int = 2,
) -> str:
    """Call OpenAI and return the text response."""
    client = get_client()

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            )
            content = response.choices[0].message.content
            if content is None:
                raise ValueError("Empty response from OpenAI")
            return content

        except openai.RateLimitError as e:
            last_error = e
            if attempt < retries:
                wait = 2 ** (attempt + 1)
                logger.warning(f"Rate limited, waiting {wait}s...")
                time.sleep(wait)
        except openai.APIError as e:
            last_error = e
            if attempt < retries:
                logger.warning(f"API error: {e}, retrying...")
                time.sleep(1)

    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last_error}")


def _clean_json(raw: str) -> Any:
    """Strip markdown fences and parse JSON."""
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def call_llm_json(
    prompt: str,
    system: str = "You are a legal document analyst. Respond ONLY with valid JSON, no markdown fences, no preamble.",
    validation_retries: int = 2,
    **kwargs: Any,
) -> Any:
    """Call OpenAI, parse as JSON. On error, show the model its mistake and retry."""
    raw = call_llm(prompt, system=system, **kwargs)

    try:
        return _clean_json(raw)
    except json.JSONDecodeError as e:
        last_error_msg = f"JSON parse error: {e}"
    
    # Retry loop: send error back to model
    for attempt in range(validation_retries):
        logger.warning(f"  JSON retry {attempt + 1}/{validation_retries}: {last_error_msg[:100]}")
        
        fix_prompt = (
            f"Your previous response was invalid.\n\n"
            f"Error: {last_error_msg}\n\n"
            f"Your response was:\n{raw[:2000]}\n\n"
            f"Please fix it. Respond ONLY with valid JSON, no markdown fences."
        )
        raw = call_llm(fix_prompt, system=system, **kwargs)

        try:
            return _clean_json(raw)
        except json.JSONDecodeError as e:
            last_error_msg = f"JSON parse error: {e}"

    raise ValueError(f"Failed to get valid JSON after {validation_retries} retries: {last_error_msg}")


def call_llm_json_validated(
    prompt: str,
    validate_fn: Callable[[Any], Any],
    system: str = "You are a legal document analyst. Respond ONLY with valid JSON, no markdown fences, no preamble.",
    validation_retries: int = 2,
    **kwargs: Any,
) -> Any:
    """Call OpenAI, parse JSON, then validate with a custom function. Retry on error."""
    raw = call_llm(prompt, system=system, **kwargs)

    last_error_msg = ""
    for attempt in range(validation_retries + 1):
        if attempt > 0:
            logger.warning(f"  Validation retry {attempt}/{validation_retries}: {last_error_msg[:120]}")
            fix_prompt = (
                f"Your previous response caused a validation error.\n\n"
                f"Error: {last_error_msg}\n\n"
                f"Your response was:\n{raw[:2000]}\n\n"
                f"Please fix it. Respond ONLY with valid JSON. Make sure no fields are null unless optional."
            )
            raw = call_llm(fix_prompt, system=system, **kwargs)

        try:
            data = _clean_json(raw)
            return validate_fn(data)
        except (json.JSONDecodeError, Exception) as e:
            last_error_msg = str(e)

    raise ValueError(f"Failed validation after {validation_retries} retries: {last_error_msg}")


# ── Embeddings ──

def generate_embedding(
    text: str,
    model: str = "text-embedding-3-small",
    dimensions: int = 1536,
) -> list[float]:
    """Generate an embedding vector for a text string."""
    client = get_client()
    response = client.embeddings.create(
        model=model,
        input=text,
        dimensions=dimensions,
    )
    return response.data[0].embedding


def generate_embeddings_batch(
    texts: list[str],
    model: str = "text-embedding-3-small",
    dimensions: int = 1536,
    batch_size: int = 100,
) -> list[list[float]]:
    """Generate embeddings for a batch of texts."""
    client = get_client()
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = client.embeddings.create(
            model=model,
            input=batch,
            dimensions=dimensions,
        )
        all_embeddings.extend([d.embedding for d in response.data])
        if i + batch_size < len(texts):
            logger.info(f"  Embedded {i + batch_size}/{len(texts)}...")

    return all_embeddings