"""Plain text, Markdown, and source code viewer."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk

MAX_TEXT_BYTES = 5 * 1024 * 1024  # 5 MiB safety cap


class TextViewer(Gtk.Box):
    """Read-only monospace text viewer with word-wrap toggle."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._build_ui()

    def _build_ui(self) -> None:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        self._text_view = Gtk.TextView()
        self._text_view.set_editable(False)
        self._text_view.set_cursor_visible(False)
        self._text_view.set_monospace(True)
        self._text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._text_view.set_top_margin(16)
        self._text_view.set_bottom_margin(16)
        self._text_view.set_left_margin(20)
        self._text_view.set_right_margin(20)

        scrolled.set_child(self._text_view)
        self.append(scrolled)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.set_margin_top(6)
        bar.set_margin_bottom(8)
        bar.set_margin_start(12)
        bar.set_margin_end(12)

        self._info_label = Gtk.Label(label="")
        self._info_label.add_css_class("dim-label")
        self._info_label.add_css_class("caption")
        self._info_label.set_hexpand(True)
        self._info_label.set_halign(Gtk.Align.START)
        bar.append(self._info_label)

        self._wrap_btn = Gtk.ToggleButton(label="Wrap")
        self._wrap_btn.set_active(True)
        self._wrap_btn.add_css_class("flat")
        self._wrap_btn.connect("toggled", self._on_wrap_toggled)
        bar.append(self._wrap_btn)

        self.append(bar)

    def _on_wrap_toggled(self, btn: Gtk.ToggleButton) -> None:
        mode = Gtk.WrapMode.WORD_CHAR if btn.get_active() else Gtk.WrapMode.NONE
        self._text_view.set_wrap_mode(mode)

    def load_file(self, path: Path) -> None:
        buf = self._text_view.get_buffer()
        try:
            size = path.stat().st_size
            truncated = False
            with path.open("rb") as fh:
                data = fh.read(MAX_TEXT_BYTES)
                if size > MAX_TEXT_BYTES:
                    truncated = True
            text = data.decode("utf-8", errors="replace")
            if truncated:
                text += "\n\n--- [File truncated at 5 MiB] ---"
            buf.set_text(text)
            lines = text.count("\n") + 1
            self._info_label.set_text(f"{lines} lines • {size:,} bytes")
        except OSError as err:
            buf.set_text(f"Could not read file: {err}")
            self._info_label.set_text("Error")

    def cleanup(self) -> None:
        self._text_view.get_buffer().set_text("")
        self._info_label.set_text("")
