from contextlib import nullcontext
from unittest.mock import Mock

import pytest

import refinekey.keyboard as keyboard


def test_copy_uses_controller_with_ctrl(monkeypatch):
    controller = Mock()
    controller.pressed.return_value = nullcontext()
    keys = Mock(ctrl="ctrl")
    monkeypatch.setattr(keyboard, "_keyboard_api", lambda: (controller, keys))

    keyboard.copy()

    controller.pressed.assert_called_once_with("ctrl")
    controller.press.assert_called_once_with("c")
    controller.release.assert_called_once_with("c")


def test_paste_reports_input_failure(monkeypatch):
    controller = Mock()
    controller.pressed.side_effect = RuntimeError("input unavailable")
    monkeypatch.setattr(keyboard, "_keyboard_api", lambda: (controller, Mock(ctrl="ctrl")))

    with pytest.raises(OSError, match=r"Ctrl\+V"):
        keyboard.paste()
