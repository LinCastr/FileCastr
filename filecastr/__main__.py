"""Entry point for FileCastr."""

from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio

from . import APP_ID
from .window import FileCastrWindow


class FileCastrApplication(Adw.Application):
    """Main GTK4 / libadwaita application."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_OPEN | Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._window: FileCastrWindow | None = None

    def _ensure_window(self) -> FileCastrWindow:
        if self._window is None:
            self._window = FileCastrWindow(self)
        return self._window

    def do_activate(self) -> None:
        win = self._ensure_window()
        win.present()

    def do_open(self, files: list[Gio.File], _n_files: int, _hint: str) -> None:
        win = self._ensure_window()
        win.present()
        if files:
            path_str = files[0].get_path()
            if path_str:
                win.open_path(Path(path_str))


def main(argv: list[str] | None = None) -> int:
    app = FileCastrApplication()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
