"""OpenAI-specific rewriting functionality."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

MODEL = "gpt-4.1-mini"
logger = logging.getLogger(__name__)


class EmptyResponseError(RuntimeError):
    pass


def _create_client(api_key: str) -> Any:
    # Kept here so importing the CLI can still report its Windows-only message
    # before an optional/runtime dependency is loaded.
    from openai import OpenAI

    return OpenAI(api_key=api_key)


def check_api_access(api_key: str) -> None:
    """Verify that the key is accepted and can access RefineKey's model."""
    _create_client(api_key).models.retrieve(MODEL)


def _prepare_request(text: str, instruction: str) -> tuple[str, str, dict[str, str]]:
    leading = re.match(r"^\s*", text).group(0)  # type: ignore[union-attr]
    trailing = re.search(r"\s*$", text).group(0)  # type: ignore[union-attr]
    end = len(text) - len(trailing) if trailing else len(text)
    content = text[len(leading):end]
    payload = {"model": MODEL, "instructions": instruction, "input": content}
    return leading, trailing, payload


def _log_request(payload: dict[str, str], *, level: int = logging.DEBUG) -> None:
    logger.log(
        level,
        "OpenAI request payload:\n%s",
        json.dumps(payload, ensure_ascii=False, indent=2),
    )


def preview_refinement(text: str, instruction: str) -> None:
    """Log the request that would be sent, without contacting OpenAI."""
    _leading, _trailing, payload = _prepare_request(text, instruction)
    _log_request(payload, level=logging.INFO)
    logger.info("Dry run enabled; OpenAI request was not sent.")


def refine_text(text: str, api_key: str, instruction: str) -> str:
    leading, trailing, payload = _prepare_request(text, instruction)
    _log_request(payload)
    response = _create_client(api_key).responses.create(**payload)
    result = response.output_text
    logger.debug("OpenAI response text:\n%s", result)
    if not result or not result.strip():
        raise EmptyResponseError("OpenAI returned an empty response")
    return leading + result + trailing
