import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import refinekey.service_client as module


def test_refine_text_uses_chat_completions_and_preserves_whitespace(monkeypatch):
    create = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Better text"))]
        )
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))

    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
    )
    result = module.refine_text(" \nBad text\r\n", config, "Configured prompt")

    assert result == " \nBetter text\r\n"
    assert create.call_args.kwargs["model"] == "fast"
    assert create.call_args.kwargs["messages"] == [
        {"role": "system", "content": "Configured prompt"},
        {"role": "user", "content": "Bad text"},
    ]


def test_refine_text_uses_responses_api_when_configured(monkeypatch):
    create = Mock(return_value=SimpleNamespace(output_text="Better text"))
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))

    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
        api_type="responses",
    )
    result = module.refine_text("Bad text", config, "Configured prompt")

    assert result == "Better text"
    assert create.call_args.kwargs == {
        "model": "fast",
        "instructions": "Configured prompt",
        "input": "Bad text",
    }


def test_check_api_access_uses_chat_completions_endpoint(monkeypatch):
    create = Mock(return_value=SimpleNamespace())
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))

    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
    )
    module.check_api_access(config)

    assert create.call_args.kwargs["model"] == "fast"
    assert create.call_args.kwargs["max_tokens"] == 1


@pytest.mark.parametrize("api_type", ["chat_completions", "responses"])
def test_preview_logs_service_request_details(caplog, api_type):
    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
        api_type=api_type,
    )

    with caplog.at_level(logging.INFO, logger="refinekey.service_client"):
        module.preview_refinement(" Selected text ", config, "Configured prompt")

    endpoint = "chat/completions" if api_type == "chat_completions" else "responses"
    assert f"https://example.com/v1/{endpoint}" in caplog.text
    assert '"Authorization": "Bearer <redacted>"' in caplog.text
    assert "service-secret" not in caplog.text
    assert "serv...cret" not in caplog.text
    assert "Configured prompt" not in caplog.text
    assert "Selected text" not in caplog.text
    assert "request was not sent" in caplog.text


def test_refine_logs_failure_details(monkeypatch, caplog):
    create = Mock(side_effect=RuntimeError("unauthorized"))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))
    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
    )

    with caplog.at_level(logging.ERROR, logger="refinekey.service_client"):
        with pytest.raises(RuntimeError, match="unauthorized"):
            module.refine_text("Bad text", config, "Configured prompt")

    assert "Service request failed" in caplog.text
    assert "https://example.com/v1/chat/completions" in caplog.text
    assert "Bearer <redacted>" in caplog.text
    assert "service-secret" not in caplog.text
    assert "serv...cret" not in caplog.text


@pytest.mark.parametrize("api_type", ["chat_completions", "responses"])
def test_refine_debug_logs_do_not_include_text_or_payload(monkeypatch, caplog, api_type):
    create = Mock(return_value=SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Private result"))],
        output_text="Private result",
    ))
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
        responses=SimpleNamespace(create=create),
    )
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))
    config = module.ServiceConfig(api_key="service-secret", api_type=api_type)

    with caplog.at_level(logging.DEBUG, logger="refinekey.service_client"):
        assert module.refine_text("Private selection", config, "Private instruction") == "Private result"

    assert "Bearer <redacted>" in caplog.text
    for private_value in ("service-secret", "serv...cret", "Private selection", "Private instruction", "Private result"):
        assert private_value not in caplog.text


@pytest.mark.parametrize("output", ["", "   "])
def test_empty_response_raises(monkeypatch, output):
    create = Mock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=output))]
        )
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))

    config = module.ServiceConfig(
        base_url="https://example.com/v1",
        api_key="service-secret",
        model="fast",
    )

    with pytest.raises(module.EmptyResponseError):
        module.refine_text("text", config, "prompt")