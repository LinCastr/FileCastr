"""PDF document viewer powered by Poppler and Cairo."""

from __future__ import annotations

from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Poppler", "0.18")

from gi.repository import Gdk, GLib, Gtk, Poppler


class PdfViewer(Gtk.Box):
    """PDF viewer with page navigation and zoom controls."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._doc: Poppler.Document | None = None
        self._page_index: int = 0
        self._n_pages: int = 0
        self._zoom: float = 1.25

        self._build_ui()

    def _build_ui(self) -> None:
        self._scrolled = Gtk.ScrolledWindow()
        self._scrolled.set_hexpand(True)
        self._scrolled.set_vexpand(True)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        container.set_halign(Gtk.Align.CENTER)
        container.set_valign(Gtk.Align.START)
        container.set_margin_top(16)
        container.set_margin_bottom(16)
        container.set_margin_start(16)
        container.set_margin_end(16)

        self._picture = Gtk.Picture()
        self._picture.set_can_shrink(False)
        self._picture.add_css_class("card")
        container.append(self._picture)

        self._scrolled.set_child(container)
        self.append(self._scrolled)

        # Bottom toolbar
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.set_halign(Gtk.Align.CENTER)
        bar.set_margin_top(6)
        bar.set_margin_bottom(8)

        self._prev_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        self._prev_btn.set_tooltip_text("Previous Page (Page Up)")
        self._prev_btn.add_css_class("flat")
        self._prev_btn.connect("clicked", lambda *_: self.prev_page())
        bar.append(self._prev_btn)

        self._page_label = Gtk.Label(label="0 / 0")
        self._page_label.add_css_class("numeric")
        self._page_label.set_width_chars(10)
        bar.append(self._page_label)

        self._next_btn = Gtk.Button.new_from_icon_name("go-next-symbolic")
        self._next_btn.set_tooltip_text("Next Page (Page Down)")
        self._next_btn.add_css_class("flat")
        self._next_btn.connect("clicked", lambda *_: self.next_page())
        bar.append(self._next_btn)

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        bar.append(sep)

        zoom_out = Gtk.Button.new_from_icon_name("zoom-out-symbolic")
        zoom_out.set_tooltip_text("Zoom Out (-)")
        zoom_out.add_css_class("flat")
        zoom_out.connect("clicked", lambda *_: self.zoom_by(0.8))
        bar.append(zoom_out)

        self._zoom_label = Gtk.Label(label="125%")
        self._zoom_label.add_css_class("numeric")
        self._zoom_label.set_width_chars(6)
        bar.append(self._zoom_label)

        zoom_in = Gtk.Button.new_from_icon_name("zoom-in-symbolic")
        zoom_in.set_tooltip_text("Zoom In (+)")
        zoom_in.add_css_class("flat")
        zoom_in.connect("clicked", lambda *_: self.zoom_by(1.25))
        bar.append(zoom_in)

        reset_zoom = Gtk.Button.new_from_icon_name("zoom-original-symbolic")
        reset_zoom.set_tooltip_text("Reset Zoom (0)")
        reset_zoom.add_css_class("flat")
        reset_zoom.connect("clicked", lambda *_: self.reset_zoom())
        bar.append(reset_zoom)

        self.append(bar)

    def load_file(self, path: Path) -> None:
        self.cleanup()
        try:
            self._doc = Poppler.Document.new_from_file(path.resolve().as_uri(), None)
        except GLib.Error as err:
            self._page_label.set_text(f"Error: {err.message}")
            return

        self._n_pages = self._doc.get_n_pages()
        self._page_index = 0
        self._zoom = 1.25
        self._render_page()

    def _render_page(self) -> None:
        if self._doc is None or self._n_pages <= 0:
            self._page_label.set_text("0 / 0")
            self._prev_btn.set_sensitive(False)
            self._next_btn.set_sensitive(False)
            return

        page = self._doc.get_page(self._page_index)
        if page is None:
            return

        pw, ph = page.get_size()
        scale_factor = max(1, self.get_scale_factor())
        render_scale = self._zoom * scale_factor
        width = max(1, int(pw * render_scale))
        height = max(1, int(ph * render_scale))

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(1.0, 1.0, 1.0)
        ctx.paint()
        ctx.scale(render_scale, render_scale)
        page.render(ctx)
        surface.flush()

        raw = surface.get_data().tobytes()
        stride = surface.get_stride()
        texture = Gdk.MemoryTexture.new(
            width,
            height,
            Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
            GLib.Bytes.new(raw),
            stride,
        )
        self._picture.set_paintable(texture)
        self._picture.set_size_request(
            max(1, int(pw * self._zoom)),
            max(1, int(ph * self._zoom)),
        )

        self._page_label.set_text(f"{self._page_index + 1} / {self._n_pages}")
        self._zoom_label.set_text(f"{int(self._zoom * 100)}%")
        self._prev_btn.set_sensitive(self._page_index > 0)
        self._next_btn.set_sensitive(self._page_index < self._n_pages - 1)

        # Scroll to top of page
        vadj = self._scrolled.get_vadjustment()
        if vadj is not None:
            vadj.set_value(0.0)

    def prev_page(self) -> None:
        if self._page_index > 0:
            self._page_index -= 1
            self._render_page()

    def next_page(self) -> None:
        if self._doc is not None and self._page_index < self._n_pages - 1:
            self._page_index += 1
            self._render_page()

    def zoom_by(self, factor: float) -> None:
        if self._doc is None:
            return
        self._zoom = max(0.4, min(4.0, self._zoom * factor))
        self._render_page()

    def reset_zoom(self) -> None:
        if self._doc is None:
            return
        self._zoom = 1.25
        self._render_page()

    def cleanup(self) -> None:
        self._doc = None
        self._n_pages = 0
        self._page_index = 0
        self._picture.set_paintable(None)
