from contextlib import nullcontext
import logging
from unittest.mock import Mock

import pytest

from refinekey.cli import run
import refinekey.cli as cli
from refinekey.config import Config, Entry


def clipboard_with(selection="original"):
    cb = Mock()
    cb.snapshot.return_value = object()
    cb.sequence_number.return_value = 12
    cb.wait_for_text.return_value = selection
    return cb


@pytest.mark.parametrize("verbose", [False, True])
def test_configure_logging_respects_verbosity_in_file_and_stderr(tmp_path, capsys, verbose):
    destination = tmp_path / "nested" / "refinekey.log"
    application_logger = logging.getLogger("refinekey")
    original_level = application_logger.level
    original_propagate = application_logger.propagate

    try:
        assert cli.configure_logging(destination, verbose=verbose) == destination
        logging.getLogger("refinekey.test").info("log file is active")
        logging.getLogger("refinekey.test").debug("verbose detail")
        for handler in application_logger.handlers:
            handler.flush()
    finally:
        for handler in list(application_logger.handlers):
            if getattr(handler, "_refinekey_handler", False):
                application_logger.removeHandler(handler)
                handler.close()
        application_logger.setLevel(original_level)
        application_logger.propagate = original_propagate

    file_contents = destination.read_text(encoding="utf-8")
    console_contents = capsys.readouterr().err
    assert "log file is active" in file_contents
    assert "log file is active" in console_contents
    assert ("verbose detail" in file_contents) is verbose
    assert ("verbose detail" in console_contents) is verbose


def test_successful_rewrite_restores_after_paste():
    cb = clipboard_with("bad text")
    events = []
    cb.set_text.side_effect = lambda text: events.append(("set", text))
    cb.restore.side_effect = lambda snapshot: events.append(("restore", snapshot))
    paste = Mock(side_effect=lambda: events.append(("paste", None)))
    snapshot = cb.snapshot.return_value

    assert run(cb, "prompt", lambda text, key, prompt: "good text", Mock(), paste,
               api_key="key", settle=lambda delay: events.append(("settle", delay))) == 0
    assert events == [("set", "good text"), ("paste", None),
                      ("settle", 0.18), ("restore", snapshot)]


def test_empty_selection_does_not_rewrite_or_paste():
    cb = clipboard_with("  \r\n")
    rewrite, paste = Mock(), Mock()
    assert run(cb, "prompt", rewrite, Mock(), paste, api_key="key") == 0
    rewrite.assert_not_called()
    paste.assert_not_called()
    cb.restore.assert_called_once_with(cb.snapshot.return_value)


def test_dry_run_needs_no_api_key_logs_preview_and_does_not_rewrite_or_paste(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cb = clipboard_with("selected text")
    preview, rewrite, paste = Mock(), Mock(), Mock()

    assert run(
        cb, "prompt", rewrite, Mock(), paste,
        dry_run=True, preview=preview,
    ) == 0

    preview.assert_called_once_with("selected text", "prompt")
    rewrite.assert_not_called()
    paste.assert_not_called()
    cb.set_text.assert_not_called()
    cb.restore.assert_called_once_with(cb.snapshot.return_value)


def test_missing_api_key_restores(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cb = clipboard_with()
    with pytest.raises(RuntimeError, match="API key is not set"):
        run(cb, "prompt")
    cb.restore.assert_called_once()


@pytest.mark.parametrize("rewrite", [
    Mock(side_effect=RuntimeError("API failed")),
    Mock(return_value=""),
])
def test_rewrite_failure_or_empty_response_never_pastes_and_restores(rewrite):
    cb = clipboard_with()
    paste = Mock()
    with pytest.raises(RuntimeError):
        run(cb, "prompt", rewrite, Mock(), paste, api_key="key")
    paste.assert_not_called()
    cb.restore.assert_called_once()


def test_copy_exception_restores_clipboard():
    cb = clipboard_with()
    with pytest.raises(OSError):
        run(cb, "prompt", Mock(), Mock(side_effect=OSError("input failed")), Mock(), api_key="key")
    cb.restore.assert_called_once()


def test_main_runs_daemon_by_default(monkeypatch):
    config = Config((Entry("prompt", "Improve", "<ctrl>+<alt>+r"),), "<ctrl>+m")
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    monkeypatch.setattr(cli, "single_instance", nullcontext)
    monkeypatch.setattr(cli, "configure_logging", Mock(return_value=cli.Path("refinekey.log")))
    daemon = Mock()
    monkeypatch.setattr(cli, "_run_daemon", daemon)

    assert cli.main([]) == 0
    cli.configure_logging.assert_called_once_with(None, verbose=False)
    daemon.assert_called_once_with(config, dry_run=False)


def test_main_runs_daemon_on_linux(monkeypatch):
    config = Config((Entry("prompt", "Improve", "<ctrl>+r"),), "<ctrl>+m")
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    monkeypatch.setattr(cli, "single_instance", nullcontext)
    monkeypatch.setattr(cli, "configure_logging", Mock(return_value=cli.Path("refinekey.log")))
    daemon = Mock()
    monkeypatch.setattr(cli, "_run_daemon", daemon)

    assert cli.main([]) == 0
    daemon.assert_called_once_with(config, dry_run=False)


def test_main_passes_dry_run_to_daemon(monkeypatch):
    config = Config((Entry("prompt", "Improve", "<ctrl>+r"),), "<ctrl>+m")
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    monkeypatch.setattr(cli, "single_instance", nullcontext)
    monkeypatch.setattr(cli, "configure_logging", Mock(return_value=cli.Path("refinekey.log")))
    daemon = Mock()
    monkeypatch.setattr(cli, "_run_daemon", daemon)

    assert cli.main(["--dry-run"]) == 0
    daemon.assert_called_once_with(config, dry_run=True)


def test_main_enables_verbose_logging(monkeypatch):
    config = Config((Entry("prompt", "Improve", "<ctrl>+r"),), "<ctrl>+m")
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    monkeypatch.setattr(cli, "single_instance", nullcontext)
    configure = Mock(return_value=cli.Path("refinekey.log"))
    monkeypatch.setattr(cli, "configure_logging", configure)
    monkeypatch.setattr(cli, "_run_daemon", Mock())

    assert cli.main(["--verbose"]) == 0
    configure.assert_called_once_with(None, verbose=True)


def test_daemon_flag_is_not_supported():
    with pytest.raises(SystemExit):
        cli.main(["--daemon"])


def test_check_validates_config_and_api(monkeypatch, tmp_path):
    config = Config(
        (Entry("prompt", "Improve"),),
        "<ctrl>+m",
        openai_api_key="configured-secret",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    check = Mock()
    monkeypatch.setattr(cli, "check_api_access", check)
    assert cli.main(["--config", str(tmp_path / "config.toml"), "check"]) == 0
    check.assert_called_once_with("secret")


def test_check_uses_config_api_key_when_environment_is_missing(monkeypatch, tmp_path):
    config = Config(
        (Entry("prompt", "Improve"),),
        "<ctrl>+m",
        openai_api_key="configured-secret",
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    check = Mock()
    monkeypatch.setattr(cli, "check_api_access", check)

    assert cli.main(["--config", str(tmp_path / "config.toml"), "check"]) == 0
    check.assert_called_once_with("configured-secret")


def test_check_uses_service_config_when_available(monkeypatch, tmp_path):
    config = Config(
        (Entry("prompt", "Improve"),),
        "<ctrl>+m",
        service_base_url="https://example.com",
        service_api_key="service-secret",
        service_model="fast",
    )
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    check = Mock()
    monkeypatch.setattr(cli, "check_service_access", check)

    assert cli.main(["--config", str(tmp_path / "config.toml"), "check"]) == 0
    check.assert_called_once()


def test_dry_run_check_skips_openai_access(monkeypatch, tmp_path):
    config = Config((Entry("prompt", "Improve"),), "<ctrl>+m")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    check = Mock()
    monkeypatch.setattr(cli, "check_api_access", check)

    assert cli.main(["--config", str(tmp_path / "config.toml"), "--dry-run", "check"]) == 0
    check.assert_not_called()


def test_verbose_check_configures_logging(monkeypatch, tmp_path):
    config = Config(
        (Entry("prompt", "Improve"),),
        "<ctrl>+m",
        service_base_url="https://example.com/v1",
        service_api_key="service-secret",
    )
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    configure = Mock(return_value=cli.Path("refinekey.log"))
    monkeypatch.setattr(cli, "configure_logging", configure)
    monkeypatch.setattr(cli, "check_service_access", Mock())

    assert cli.main(["--config", str(tmp_path / "config.toml"), "--verbose", "check"]) == 0
    configure.assert_called_once_with(None, verbose=True)


def test_daemon_registers_entry_and_menu_hotkeys(monkeypatch):
    config = Config((Entry("one", "Named", "key-1"), Entry("two", "Menu only")), "menu-key")
    monitored = Mock()
    monkeypatch.setattr(cli, "monitor", monitored)
    cli._run_daemon(config)
    hotkeys = monitored.call_args.args[0]
    assert set(hotkeys) == {"key-1", "menu-key"}


def test_daemon_logs_and_runs_named_action_in_dry_run(monkeypatch, caplog):
    config = Config(
        (Entry("one", "Named", "key-1"),),
        "menu-key",
        openai_api_key="configured-secret",
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    clipboard = Mock()
    rewrite = Mock()
    monkeypatch.setattr(cli, "platform_clipboard", Mock(return_value=clipboard))
    monkeypatch.setattr(cli, "run", rewrite)

    def invoke_action(hotkeys):
        hotkeys["key-1"]()

    monkeypatch.setattr(cli, "monitor", invoke_action)

    with caplog.at_level("DEBUG", logger="refinekey.cli"):
        cli._run_daemon(config, dry_run=True)

    # When service config is available, it uses service_refine_text with service_config
    assert rewrite.call_count == 1
    call_args = rewrite.call_args
    assert call_args.args[0] == clipboard
    assert call_args.args[1] == "one"
    assert call_args.kwargs["dry_run"] is True
    assert call_args.kwargs["api_key"] == "configured-secret"
    assert "Running action: Named" in caplog.text


def test_daemon_uses_service_config_when_base_url_is_configured(monkeypatch):
    config = Config(
        (Entry("one", "Named", "key-1"),),
        "menu-key",
        service_base_url="https://example.com/v1",
        service_api_key="service-secret",
    )
    clipboard = Mock()
    rewrite = Mock()
    monkeypatch.setattr(cli, "platform_clipboard", Mock(return_value=clipboard))
    monkeypatch.setattr(cli, "run", rewrite)

    def invoke_action(hotkeys):
        hotkeys["key-1"]()

    monkeypatch.setattr(cli, "monitor", invoke_action)

    cli._run_daemon(config, dry_run=False)

    call_args = rewrite.call_args
    assert call_args.args[0] == clipboard
    assert call_args.args[1] == "one"
    assert call_args.kwargs["rewrite"] is cli.service_refine_text
    assert call_args.kwargs["api_key"] is None
    assert call_args.kwargs["service_config"].base_url == "https://example.com/v1"


def test_openai_mode_does_not_switch_to_service_without_base_url(monkeypatch):
    config = Config(
        (Entry("prompt", "Improve"),),
        "<ctrl>+m",
        openai_api_key="configured-secret",
    )

    assert cli._resolve_service_config(config) is None
