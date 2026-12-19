from unittest.mock import Mock
from types import SimpleNamespace

import pytest

import refinekey.clipboard as module


def test_snapshot_collects_all_readable_formats(monkeypatch):
    api = Mock()
    api.EnumClipboardFormats.side_effect = [1, 2, 0]
    api.GetClipboardData.side_effect = ["text", b"binary"]
    monkeypatch.setattr(module, "win32clipboard", api)
    cb = module.WindowsClipboard(retries=1)
    snapshot = cb.snapshot()
    assert snapshot.formats == [(1, "text"), (2, b"binary")]
    api.CloseClipboard.assert_called_once()


def test_clipboard_is_closed_when_read_raises(monkeypatch):
    api = Mock()
    api.EnumClipboardFormats.side_effect = RuntimeError("broken")
    monkeypatch.setattr(module, "win32clipboard", api)
    cb = module.WindowsClipboard(retries=1)
    with pytest.raises(module.ClipboardError):
        cb.snapshot()
    api.CloseClipboard.assert_called_once()


def test_restore_writes_each_saved_format(monkeypatch):
    api = Mock()
    monkeypatch.setattr(module, "win32clipboard", api)
    cb = module.WindowsClipboard(retries=1)
    cb.restore(module.ClipboardSnapshot([(13, "text"), (99, b"data")]))
    assert api.SetClipboardData.call_args_list == [
        ((13, "text"),), ((99, b"data"),)
    ]


def test_linux_clipboard_snapshots_polls_and_restores(monkeypatch):
    values = iter(["diagnostic", "original", "", "selected"])
    backend = SimpleNamespace(paste=Mock(side_effect=lambda: next(values)), copy=Mock())
    monkeypatch.setattr(module.importlib, "import_module", Mock(return_value=backend))
    cb = module.LinuxClipboard(poll_delay=0)

    assert cb.snapshot() == module.LinuxClipboardSnapshot("original")
    assert cb.sequence_number() == ""
    assert cb.wait_for_text("") == "selected"
    cb.restore(module.LinuxClipboardSnapshot("original"))
    backend.copy.assert_called_once_with("original")


def test_platform_clipboard_selects_linux_implementation(monkeypatch):
    clipboard = Mock()
    monkeypatch.setattr(module.sys, "platform", "linux")
    monkeypatch.setattr(module, "LinuxClipboard", Mock(return_value=clipboard))
    assert module.platform_clipboard() is clipboard
