"""Service client abstraction for different LLM providers (OpenAI, llmaas, etc.)."""

from __future__ import annotations

import json
import logging
from typing import Any

SUPPORTED_API_TYPES = {"chat_completions", "responses"}
logger = logging.getLogger(__name__)


class EmptyResponseError(RuntimeError):
    pass


class ServiceConfig:
    """Configuration for a service provider."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str = "fast",
        api_type: str = "chat_completions",
    ) -> None:
        normalized_api_type = api_type.strip().lower()
        if normalized_api_type not in SUPPORTED_API_TYPES:
            supported = ", ".join(sorted(SUPPORTED_API_TYPES))
            raise RuntimeError(
                f"Unsupported service API type {api_type!r}. Expected one of: {supported}"
            )
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.api_type = normalized_api_type


def _create_client(config: ServiceConfig) -> Any:
    """Create a service client based on configuration."""
    # Kept here so importing the CLI can still report its Windows-only message
    # before an optional/runtime dependency is loaded.
    from openai import OpenAI

    client_args: dict[str, Any] = {"api_key": config.api_key}
    if config.base_url:
        client_args["base_url"] = config.base_url

    return OpenAI(**client_args)


def _endpoint_path(api_type: str) -> str:
    if api_type == "chat_completions":
        return "/chat/completions"
    return "/responses"


def _endpoint_url(config: ServiceConfig) -> str:
    base_url = (config.base_url or "https://api.openai.com/v1").rstrip("/")
    return f"{base_url}{_endpoint_path(config.api_type)}"


def _redact_api_key(api_key: str | None) -> str:
    if not api_key:
        return "<missing>"
    return "<redacted>"


def _log_request(config: ServiceConfig, *, level: int = logging.DEBUG) -> None:
    logger.log(
        level,
        "Service request details:\n%s",
        json.dumps(
            {
                "method": "POST",
                "url": _endpoint_url(config),
                "api_type": config.api_type,
                "headers": {
                    "Authorization": f"Bearer {_redact_api_key(config.api_key)}",
                    "Content-Type": "application/json",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


def _log_failure(config: ServiceConfig) -> None:
    logger.exception(
        "Service request failed: method=POST url=%s api_type=%s authorization=%s",
        _endpoint_url(config),
        config.api_type,
        f"Bearer {_redact_api_key(config.api_key)}",
    )


def check_api_access(config: ServiceConfig) -> None:
    """Verify that the configuration is accepted and can access the service."""
    client = _create_client(config)
    if config.api_type == "chat_completions":
        payload = {
            "model": config.model,
            "messages": [{"role": "user", "content": "Reply with OK."}],
            "max_tokens": 1,
        }
        _log_request(config)
        try:
            client.chat.completions.create(**payload)
        except Exception:
            _log_failure(config)
            raise
        return

    payload = {
        "model": config.model,
        "instructions": "Reply with OK.",
        "input": "ping",
    }
    _log_request(config)
    try:
        client.responses.create(**payload)
    except Exception:
        _log_failure(config)
        raise


def _split_text(text: str) -> tuple[str, str, str]:
    import re

    leading = re.match(r"^\s*", text).group(0)  # type: ignore[union-attr]
    trailing = re.search(r"\s*$", text).group(0)  # type: ignore[union-attr]
    end = len(text) - len(trailing) if trailing else len(text)
    content = text[len(leading):end]
    return leading, trailing, content


def _prepare_responses_request(content: str, instruction: str, model: str) -> dict[str, str]:
    return {"model": model, "instructions": instruction, "input": content}


def _prepare_chat_completions_request(content: str, instruction: str, model: str) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": content},
        ],
    }


def _extract_chat_completions_text(response: Any) -> str | None:
    choices = getattr(response, "choices", None)
    if not choices:
        return None

    message = getattr(choices[0], "message", None)
    if message is None:
        return None

    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None

    fragments: list[str] = []
    for item in content:
        text = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
        if text:
            fragments.append(text)
    return "".join(fragments) if fragments else None


def preview_refinement(text: str, config: ServiceConfig, instruction: str) -> None:
    """Log service request metadata without contacting the service."""
    _log_request(config, level=logging.INFO)
    logger.info("Dry run enabled; service request was not sent.")


def refine_text(text: str, config: ServiceConfig, instruction: str) -> str:
    """Refine text using the configured service."""
    leading, trailing, content = _split_text(text)
    client = _create_client(config)

    if config.api_type == "chat_completions":
        payload = _prepare_chat_completions_request(content, instruction, config.model)
        _log_request(config)
        try:
            response = client.chat.completions.create(**payload)
        except Exception:
            _log_failure(config)
            raise
        result = _extract_chat_completions_text(response)
    else:
        payload = _prepare_responses_request(content, instruction, config.model)
        _log_request(config)
        try:
            response = client.responses.create(**payload)
        except Exception:
            _log_failure(config)
            raise
        result = response.output_text

    if not result or not result.strip():
        raise EmptyResponseError("Service returned an empty response")
    return leading + result + trailing
