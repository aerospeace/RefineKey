import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import refinekey.openai_client as module


def test_uses_responses_api_preserves_whitespace_and_logs_request_and_result(monkeypatch, caplog):
    create = Mock(return_value=SimpleNamespace(output_text="Better text"))
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    factory = Mock(return_value=client)
    monkeypatch.setattr(module, "_create_client", factory)
    with caplog.at_level(logging.DEBUG, logger="refinekey.openai_client"):
        assert module.refine_text(" \nBad text\r\n", "secret", "Configured prompt") == " \nBetter text\r\n"
    factory.assert_called_once_with("secret")
    assert create.call_args.kwargs["model"] == module.MODEL
    assert create.call_args.kwargs["input"] == "Bad text"
    assert create.call_args.kwargs["instructions"] == "Configured prompt"
    assert '"input": "Bad text"' in caplog.text
    assert "OpenAI response text" in caplog.text
    assert "Better text" in caplog.text


def test_live_request_and_result_are_hidden_at_default_log_level(monkeypatch, caplog):
    create = Mock(return_value=SimpleNamespace(output_text="Better text"))
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))

    with caplog.at_level(logging.INFO, logger="refinekey.openai_client"):
        module.refine_text("Bad text", "secret", "Configured prompt")

    assert "OpenAI request payload" not in caplog.text
    assert "OpenAI response text" not in caplog.text


def test_preview_logs_payload_without_creating_client(monkeypatch, caplog):
    factory = Mock()
    monkeypatch.setattr(module, "_create_client", factory)

    with caplog.at_level(logging.INFO, logger="refinekey.openai_client"):
        module.preview_refinement(" Selected text ", "Configured prompt")

    factory.assert_not_called()
    assert '"input": "Selected text"' in caplog.text
    assert "request was not sent" in caplog.text


@pytest.mark.parametrize("output", ["", "   "])
def test_empty_response_raises(monkeypatch, output):
    client = SimpleNamespace(responses=SimpleNamespace(
        create=Mock(return_value=SimpleNamespace(output_text=output))))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))
    with pytest.raises(module.EmptyResponseError):
        module.refine_text("text", "secret", "prompt")


def test_check_api_access_retrieves_configured_model(monkeypatch):
    client = SimpleNamespace(models=SimpleNamespace(retrieve=Mock()))
    monkeypatch.setattr(module, "_create_client", Mock(return_value=client))
    module.check_api_access("secret")
    client.models.retrieve.assert_called_once_with(module.MODEL)
