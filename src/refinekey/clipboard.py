"""Platform clipboard implementations used by the rewrite workflow."""

from __future__ import annotations

import importlib
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable

win32clipboard: Any = None


class ClipboardError(RuntimeError):
    pass


@dataclass
class ClipboardSnapshot:
    formats: list[tuple[int, Any]]


class WindowsClipboard:
    def __init__(self, retries: int = 10, retry_delay: float = 0.02) -> None:
        global win32clipboard
        if win32clipboard is None and sys.platform == "win32":
            win32clipboard = importlib.import_module("win32clipboard")
        if win32clipboard is None:
            raise ClipboardError("Windows clipboard support is unavailable")
        self.retries = retries
        self.retry_delay = retry_delay

    def _opened(self, operation: Callable[[], Any]) -> Any:
        last_error: Exception | None = None
        for _ in range(self.retries):
            try:
                win32clipboard.OpenClipboard()
                try:
                    return operation()
                finally:
                    win32clipboard.CloseClipboard()
            except Exception as exc:
                last_error = exc
                time.sleep(self.retry_delay)
        raise ClipboardError("Unable to access the clipboard") from last_error

    def snapshot(self) -> ClipboardSnapshot:
        def read() -> ClipboardSnapshot:
            items: list[tuple[int, Any]] = []
            fmt = 0
            while True:
                fmt = win32clipboard.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                try:
                    items.append((fmt, win32clipboard.GetClipboardData(fmt)))
                except Exception:
                    # Handle-only and owner-rendered formats cannot always be cloned.
                    continue
            return ClipboardSnapshot(items)
        return self._opened(read)

    def restore(self, snapshot: ClipboardSnapshot) -> None:
        def write() -> None:
            win32clipboard.EmptyClipboard()
            for fmt, value in snapshot.formats:
                try:
                    win32clipboard.SetClipboardData(fmt, value)
                except Exception:
                    continue
        self._opened(write)

    def clear(self) -> None:
        self._opened(win32clipboard.EmptyClipboard)

    def sequence_number(self) -> int:
        return int(win32clipboard.GetClipboardSequenceNumber())

    def wait_for_text(self, previous_sequence: int, timeout: float = 0.6) -> str | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.sequence_number() != previous_sequence:
                def read() -> str | None:
                    if not win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                        return None
                    return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT))
                return self._opened(read)
            time.sleep(0.01)
        return None

    def set_text(self, text: str) -> None:
        def write() -> None:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
        self._opened(write)


@dataclass
class LinuxClipboardSnapshot:
    """The portable text content which can be preserved on Linux."""

    text: str


class LinuxClipboard:
    """Linux clipboard access through pyperclip's Wayland/X11 backends."""

    def __init__(self, poll_delay: float = 0.01) -> None:
        try:
            self._pyperclip = importlib.import_module("pyperclip")
            self._pyperclip.paste()
        except Exception as exc:
            raise ClipboardError(
                "Linux clipboard support is unavailable; install wl-clipboard "
                "(Wayland) or xclip/xsel (X11)"
            ) from exc
        self.poll_delay = poll_delay

    def _text(self) -> str:
        value = self._pyperclip.paste()
        return value if isinstance(value, str) else str(value)

    def snapshot(self) -> LinuxClipboardSnapshot:
        return LinuxClipboardSnapshot(self._text())

    def restore(self, snapshot: LinuxClipboardSnapshot) -> None:
        self.set_text(snapshot.text)

    def clear(self) -> None:
        self.set_text("")

    def sequence_number(self) -> str:
        # Linux has no portable clipboard sequence counter. The content itself
        # is sufficient because run() clears it before sending Copy.
        return self._text()

    def wait_for_text(self, previous_sequence: str, timeout: float = 0.6) -> str | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            text = self._text()
            if text != previous_sequence:
                return text
            time.sleep(self.poll_delay)
        return None

    def set_text(self, text: str) -> None:
        self._pyperclip.copy(text)


def platform_clipboard() -> WindowsClipboard | LinuxClipboard:
    """Create the clipboard implementation for the current platform."""
    if sys.platform == "win32":
        return WindowsClipboard()
    if sys.platform.startswith("linux"):
        return LinuxClipboard()
    raise ClipboardError(f"RefineKey does not support {sys.platform!r}")
