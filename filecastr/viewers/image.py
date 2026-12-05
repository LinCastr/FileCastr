"""Image viewer with zoom, fit-to-window, rotation, and animated GIF support."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk


class ImageViewer(Gtk.Box):
    """Universal image viewer supporting static and animated images."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._pixbuf: GdkPixbuf.Pixbuf | None = None
        self._anim_iter: GdkPixbuf.PixbufAnimationIter | None = None
        self._anim_timer_id: int | None = None
        self._zoom: float = 1.0
        self._fit_mode: bool = True
        self._rotation: int = 0  # 0, 90, 180, 270

        self._build_ui()

    def _build_ui(self) -> None:
        self._scrolled = Gtk.ScrolledWindow()
        self._scrolled.set_hexpand(True)
        self._scrolled.set_vexpand(True)

        self._picture = Gtk.Picture()
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.set_can_shrink(True)
        self._picture.set_halign(Gtk.Align.CENTER)
        self._picture.set_valign(Gtk.Align.CENTER)

        self._scrolled.set_child(self._picture)
        self.append(self._scrolled)

        # Bottom toolbar
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bar.set_halign(Gtk.Align.CENTER)
        bar.set_margin_top(6)
        bar.set_margin_bottom(8)

        zoom_out = Gtk.Button.new_from_icon_name("zoom-out-symbolic")
        zoom_out.set_tooltip_text("Zoom Out (-)")
        zoom_out.add_css_class("flat")
        zoom_out.connect("clicked", lambda *_: self.zoom_by(0.8))
        bar.append(zoom_out)

        self._zoom_label = Gtk.Label(label="Fit")
        self._zoom_label.set_width_chars(6)
        self._zoom_label.add_css_class("numeric")
        bar.append(self._zoom_label)

        zoom_in = Gtk.Button.new_from_icon_name("zoom-in-symbolic")
        zoom_in.set_tooltip_text("Zoom In (+)")
        zoom_in.add_css_class("flat")
        zoom_in.connect("clicked", lambda *_: self.zoom_by(1.25))
        bar.append(zoom_in)

        fit_btn = Gtk.Button.new_from_icon_name("zoom-fit-best-symbolic")
        fit_btn.set_tooltip_text("Fit to Window (0)")
        fit_btn.add_css_class("flat")
        fit_btn.connect("clicked", lambda *_: self.reset_fit())
        bar.append(fit_btn)

        rotate_btn = Gtk.Button.new_from_icon_name("object-rotate-right-symbolic")
        rotate_btn.set_tooltip_text("Rotate 90° (R)")
        rotate_btn.add_css_class("flat")
        rotate_btn.connect("clicked", lambda *_: self.rotate_90())
        bar.append(rotate_btn)

        self._info_label = Gtk.Label(label="")
        self._info_label.add_css_class("dim-label")
        self._info_label.add_css_class("caption")
        self._info_label.set_margin_start(12)
        bar.append(self._info_label)

        self.append(bar)

    def load_file(self, path: Path) -> None:
        self.cleanup()
        self._zoom = 1.0
        self._fit_mode = True
        self._rotation = 0

        try:
            anim = GdkPixbuf.PixbufAnimation.new_from_file(str(path))
            if not anim.is_static_image():
                self._anim_iter = anim.get_iter(None)
                self._pixbuf = self._anim_iter.get_pixbuf()
                self._render()
                delay = max(20, self._anim_iter.get_delay_time())
                self._anim_timer_id = GLib.timeout_add(delay, self._on_anim_tick)
                return
            self._pixbuf = anim.get_static_image()
            self._render()
        except GLib.Error:
            # Fallback to Gdk.Texture directly (e.g., formats handled by GTK loaders)
            try:
                texture = Gdk.Texture.new_from_filename(str(path))
                self._picture.set_paintable(texture)
                self._picture.set_size_request(-1, -1)
                self._info_label.set_text(
                    f"{texture.get_width()} × {texture.get_height()}"
                )
                self._zoom_label.set_text("Fit")
            except GLib.Error as err:
                self._info_label.set_text(f"Could not open image: {err.message}")

    def _on_anim_tick(self) -> bool:
        if self._anim_iter is None:
            return False
        self._anim_iter.advance(None)
        self._pixbuf = self._anim_iter.get_pixbuf()
        self._render()
        delay = self._anim_iter.get_delay_time()
        if delay < 0:
            self._anim_timer_id = None
            return False
        self._anim_timer_id = GLib.timeout_add(max(20, delay), self._on_anim_tick)
        return False

    def _render(self) -> None:
        if self._pixbuf is None:
            return
        pb = self._pixbuf
        if self._rotation != 0:
            rot_map = {
                90: GdkPixbuf.PixbufRotation.CLOCKWISE,
                180: GdkPixbuf.PixbufRotation.UPSIDEDOWN,
                270: GdkPixbuf.PixbufRotation.COUNTERCLOCKWISE,
            }
            pb = pb.rotate_simple(rot_map[self._rotation])

        texture = Gdk.Texture.new_for_pixbuf(pb)
        self._picture.set_paintable(texture)

        w, h = pb.get_width(), pb.get_height()
        self._info_label.set_text(f"{w} × {h}")

        if self._fit_mode:
            self._picture.set_can_shrink(True)
            self._picture.set_size_request(-1, -1)
            self._zoom_label.set_text("Fit")
        else:
            self._picture.set_can_shrink(False)
            self._picture.set_size_request(
                max(1, int(w * self._zoom)),
                max(1, int(h * self._zoom)),
            )
            self._zoom_label.set_text(f"{int(self._zoom * 100)}%")

    def zoom_by(self, factor: float) -> None:
        if self._pixbuf is None:
            return
        self._fit_mode = False
        self._zoom = max(0.1, min(8.0, self._zoom * factor))
        self._render()

    def reset_fit(self) -> None:
        self._fit_mode = True
        self._zoom = 1.0
        self._render()

    def rotate_90(self) -> None:
        if self._pixbuf is None:
            return
        self._rotation = (self._rotation + 90) % 360
        self._render()

    def cleanup(self) -> None:
        if self._anim_timer_id is not None:
            GLib.source_remove(self._anim_timer_id)
            self._anim_timer_id = None
        self._anim_iter = None
        self._pixbuf = None
        self._picture.set_paintable(None)
