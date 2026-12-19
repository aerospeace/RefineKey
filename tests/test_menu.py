from types import SimpleNamespace
from unittest.mock import Mock

import refinekey.menu as module


class FakeRoot:
    def __init__(self):
        self.destroy = Mock()
        self.popup_action = lambda _menu: None
        self.pending_action = None
        self.pending_popup_menu = None
        self.focused = False
        self.non_modal_popup = False
        self.waited_for_dismissal = False

    def withdraw(self):
        pass

    def winfo_pointerx(self):
        return 10

    def winfo_pointery(self):
        return 20

    def overrideredirect(self, enabled):
        assert enabled

    def attributes(self, name, value):
        assert (name, value) in (("-alpha", 0.0), ("-topmost", True))

    def geometry(self, geometry):
        assert geometry == "1x1+10+20"

    def deiconify(self):
        pass

    def lift(self):
        pass

    def update_idletasks(self):
        pass

    def focus_force(self):
        self.focused = True

    def update(self):
        if self.pending_action is not None:
            action, self.pending_action = self.pending_action, None
            action()

    def wait_variable(self, variable):
        self.waited_for_dismissal = True
        menu, self.pending_popup_menu = self.pending_popup_menu, None
        assert menu is not None and menu.mapped
        self.popup_action(menu)
        menu.unpost()
        assert variable.value


class FakeBooleanVar:
    def __init__(self, _root, *, value):
        self.value = value

    def set(self, value):
        self.value = value


class FakeMenu:
    def __init__(self, root, tearoff):
        self.root = root
        self.commands = []
        self.separators = []
        self.active = None
        self.posted = None
        self.mapped = False
        self.postcommand = None
        self.unmap_callbacks = []

    def add_command(self, *, label, command):
        self.commands.append((label, command))

    def add_separator(self):
        self.separators.append(len(self.commands))

    def configure(self, *, postcommand):
        self.postcommand = postcommand

    def bind(self, sequence, callback, *, add):
        assert sequence == "<Unmap>"
        assert add == "+"
        self.unmap_callbacks.append(callback)

    def tk_popup(self, x, y):
        self.posted = (x, y)
        self.mapped = True
        assert self.root.focused
        assert self.postcommand is not None
        self.postcommand()
        if self.root.non_modal_popup:
            self.root.pending_popup_menu = self
        else:
            self.root.popup_action(self)
            self.unpost()

    def activate(self, index):
        self.active = index

    def invoke(self, index):
        assert index == "active"
        self.commands[self.active][1]()

    def unpost(self):
        was_mapped = self.mapped
        self.mapped = False
        if was_mapped:
            for callback in self.unmap_callbacks:
                callback(SimpleNamespace(widget=self))

    def winfo_ismapped(self):
        return self.mapped


def install_fake_tk(monkeypatch):
    root = FakeRoot()
    holder = SimpleNamespace(menu=None)

    def make_menu(parent, tearoff):
        holder.menu = FakeMenu(parent, tearoff)
        return holder.menu

    monkeypatch.setitem(__import__("sys").modules, "tkinter", SimpleNamespace(
        Tk=lambda: root,
        Menu=make_menu,
        BooleanVar=FakeBooleanVar,
    ))
    return root, holder


def test_click_runs_selected_action_and_initially_highlights_first(monkeypatch):
    root, holder = install_fake_tk(monkeypatch)
    first, second = Mock(), Mock()
    root.popup_action = lambda menu: menu.commands[1][1]()
    module.show_context_menu([("First", first), ("Second", second)])

    assert holder.menu.posted == (10, 20)
    assert holder.menu.active == 0
    first.assert_not_called()
    second.assert_called_once_with()


def test_escape_closes_without_running_an_action(monkeypatch):
    install_fake_tk(monkeypatch)
    action = Mock()

    module.show_context_menu([("Action", action)])

    action.assert_not_called()


def test_cancel_is_last_separated_entry_and_runs_no_action(monkeypatch):
    root, holder = install_fake_tk(monkeypatch)
    action = Mock()
    root.popup_action = lambda menu: menu.commands[-1][1]()

    module.show_context_menu([("Action", action)])

    assert holder.menu.separators == [1]
    assert [label for label, _command in holder.menu.commands] == ["Action", "Cancel"]
    action.assert_not_called()


def test_enter_runs_initially_active_first_action(monkeypatch):
    root, _holder = install_fake_tk(monkeypatch)
    first, second = Mock(), Mock()
    root.popup_action = lambda menu: menu.invoke("active")

    module.show_context_menu([("First", first), ("Second", second)])

    first.assert_called_once_with()
    second.assert_not_called()


def test_empty_menu_returns_without_creating_tk(monkeypatch):
    tkinter = SimpleNamespace(Tk=Mock())
    monkeypatch.setitem(__import__("sys").modules, "tkinter", tkinter)
    module.show_context_menu([])
    tkinter.Tk.assert_not_called()


def test_native_popup_does_not_start_a_second_event_loop(monkeypatch):
    root, _holder = install_fake_tk(monkeypatch)
    action = Mock()
    root.mainloop = Mock()
    root.popup_action = lambda menu: menu.commands[0][1]()
    module.show_context_menu([("Action", action)])

    action.assert_called_once_with()
    root.mainloop.assert_not_called()
    root.destroy.assert_called_once_with()


def test_x11_popup_waits_for_dismissal_before_destroying_menu(monkeypatch):
    root, holder = install_fake_tk(monkeypatch)
    root.non_modal_popup = True
    action = Mock()
    root.popup_action = lambda menu: menu.commands[0][1]()

    module.show_context_menu([("Action", action)])

    assert root.waited_for_dismissal
    assert not holder.menu.mapped
    action.assert_called_once_with()
    root.destroy.assert_called_once_with()


def test_native_command_queued_until_after_popup_is_dispatched(monkeypatch):
    root, _holder = install_fake_tk(monkeypatch)
    action = Mock()

    def queue_selection(menu):
        root.pending_action = menu.commands[0][1]

    root.popup_action = queue_selection
    module.show_context_menu([("Action", action)])

    action.assert_called_once_with()
