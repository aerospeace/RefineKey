import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import refinekey.hotkey as module


class FakeHotKey:
    def __init__(self, keys, on_activate):
        self.keys = set(keys)
        self.on_activate = on_activate
        self.pressed = set()
        self.activated = False

    @staticmethod
    def parse(shortcut):
        return set(shortcut.split("+"))

    def press(self, key):
        self.pressed.add(key)
        if self.keys <= self.pressed and not self.activated:
            self.activated = True
            self.on_activate()

    def release(self, key):
        self.pressed.discard(key)
        if not self.keys <= self.pressed:
            self.activated = False


class FakeListener:
    def __init__(self, *, on_press, on_release):
        self.on_press = on_press
        self.on_release = on_release

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    @staticmethod
    def canonical(key):
        return key

    def join(self):
        self.on_press("ctrl")
        self.on_press("r")
        self.on_release("r")
        self.on_release("ctrl")


def test_detected_registered_hotkey_is_logged_before_callback(monkeypatch, caplog):
    keyboard = SimpleNamespace(HotKey=FakeHotKey, Listener=FakeListener)
    monkeypatch.setitem(sys.modules, "pynput", SimpleNamespace(keyboard=keyboard))
    callback = Mock()

    with caplog.at_level(logging.DEBUG, logger="refinekey.hotkey"):
        module.monitor({"ctrl+r": callback})

    callback.assert_called_once_with()
    assert "Detected registered hotkey: ctrl+r" in caplog.text
