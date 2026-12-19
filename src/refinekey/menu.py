"""Small native contextual menu used to select a named transformation."""

from __future__ import annotations

from collections.abc import Callable, Sequence


def show_context_menu(items: Sequence[tuple[str, Callable[[], None]]]) -> None:
    """Display *items* at the pointer and invoke the chosen callback."""
    import tkinter as tk

    if not items:
        return

    root = tk.Tk()
    root.withdraw()
    chosen: list[Callable[[], None]] = []
    menu = tk.Menu(root, tearoff=False)
    dismissed = tk.BooleanVar(root, value=False)

    for name, callback in items:
        menu.add_command(label=name, command=lambda cb=callback: chosen.append(cb))
    menu.add_separator()
    menu.add_command(label="Cancel", command=lambda: None)
    menu.bind("<Unmap>", lambda _event: dismissed.set(True), add="+")

    try:
        x, y = root.winfo_pointerx(), root.winfo_pointery()

        # A menu owned by a withdrawn window can be clicked, but Windows keeps
        # keyboard focus in the application that was previously active.  Make
        # an invisible owner foreground first; destroying it below returns
        # focus to the previous application.
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.attributes("-topmost", True)
        root.geometry(f"1x1+{x}+{y}")
        root.deiconify()
        root.lift()
        root.update_idletasks()
        root.focus_force()
        root.update()

        # On Windows, native menu posting is modal and returns after dismissal.
        # On X11, tk_popup posts the menu and returns immediately, expecting an
        # event loop to process painting and input.  Wait only when it remains
        # mapped; the Unmap binding above covers selection, Cancel, Escape, and
        # clicking elsewhere without introducing a second Windows event loop.
        # Activate the first command from postcommand because posting can reset
        # an entry activated before the native menu is constructed.
        menu.configure(postcommand=lambda: menu.activate(0))
        menu.tk_popup(x, y)
        if menu.winfo_ismapped():
            root.wait_variable(dismissed)
        # Windows dispatches the selected native-menu command after the popup
        # call returns.  Drain that pending event before destroying its Tk
        # interpreter.  This also drains any final X11 unmap events.
        root.update()
    finally:
        menu.unpost()
        root.destroy()
    if chosen:
        chosen[0]()
