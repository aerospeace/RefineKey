"""Keyboard input helpers built on pynput."""

from __future__ import annotations

from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def _keyboard_api() -> tuple[Any, Any]:
    """Create one controller lazily so non-Windows CLI imports remain safe."""
    from pynput.keyboard import Controller, Key

    return Controller(), Key


def _send_ctrl_key(key: str) -> None:
    controller, special_keys = _keyboard_api()
    try:
        with controller.pressed(special_keys.ctrl):
            controller.press(key)
            controller.release(key)
    except Exception as exc:
        raise OSError(f"Unable to simulate Ctrl+{key.upper()}") from exc


def copy() -> None:
    """Send Ctrl+C to the foreground application."""
    _send_ctrl_key("c")


def paste() -> None:
    """Send Ctrl+V to the foreground application."""
    _send_ctrl_key("v")
