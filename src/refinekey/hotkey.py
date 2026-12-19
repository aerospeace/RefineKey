"""Optional global-hotkey daemon support."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

logger = logging.getLogger(__name__)


def monitor(hotkeys: Mapping[str, Callable[[], None]]) -> None:
    """Block forever and dispatch each configured global shortcut."""
    from pynput import keyboard

    try:
        parsed = [
            (name, keyboard.HotKey.parse(name), callback)
            for name, callback in hotkeys.items()
        ]
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"Invalid keyboard hotkey: {exc}") from exc

    pending: list[tuple[str, Callable[[], None]]] = []
    pressed: set[object] = set()
    active = [
        keyboard.HotKey(
            keys,
            lambda name=name, cb=callback: pending.append((name, cb)),
        )
        for name, keys, callback in parsed
    ]

    def on_press(key: object) -> None:
        canonical = listener.canonical(key)
        pressed.add(canonical)
        for shortcut in active:
            shortcut.press(canonical)

    def on_release(key: object) -> None:
        canonical = listener.canonical(key)
        for shortcut in active:
            shortcut.release(canonical)
        pressed.discard(canonical)
        callbacks = (
            list(pending)
            if pending and not any(set(keys) & pressed for _name, keys, _callback in parsed)
            else []
        )
        if callbacks:
            pending.clear()
        for name, callback in callbacks:
            logger.debug("Detected registered hotkey: %s", name)
            callback()

    with keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
        listener.join()
