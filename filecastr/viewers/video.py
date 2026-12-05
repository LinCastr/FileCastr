"""Video player viewer powered by libmpv (SW render -> Gtk.Picture) with right-click Loop menu."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk

from ..mpv_backend import MpvPlayer
from .audio import format_seconds


class VideoViewer(Gtk.Box):
    """Universal video player with right-click Loop checkbox menu."""

    def __init__(self, *, audio_output: str | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._audio_output = audio_output
        self._path: Path | None = None
        self._player: MpvPlayer | None = None
        self._timer_id: int | None = None
        self._is_playing: bool = False
        self._loop_enabled: bool = False
        self._is_muted: bool = False
        self._duration_sec: float = 0.0
        self._syncing_loop_btn: bool = False

        self._render_lock = threading.Lock()
        self._render_scheduled: bool = False

        self._setup_actions()
        self._build_ui()
        self._setup_context_menu()

    # ------------------------------------------------------------------
    # Actions & Right-click Context Menu
    # ------------------------------------------------------------------

    def _setup_actions(self) -> None:
        self._action_group = Gio.SimpleActionGroup()

        self._loop_action = Gio.SimpleAction.new_stateful(
            "loop", None, GLib.Variant.new_boolean(False)
        )
        self._loop_action.connect("change-state", self._on_loop_change_state)
        self._action_group.add_action(self._loop_action)

        self._play_pause_action = Gio.SimpleAction.new("play-pause", None)
        self._play_pause_action.connect("activate", lambda *_: self.toggle_play_pause())
        self._action_group.add_action(self._play_pause_action)

        self._restart_action = Gio.SimpleAction.new("restart", None)
        self._restart_action.connect("activate", lambda *_: self.restart())
        self._action_group.add_action(self._restart_action)

        self._mute_action = Gio.SimpleAction.new_stateful(
            "mute", None, GLib.Variant.new_boolean(False)
        )
        self._mute_action.connect("change-state", self._on_mute_change_state)
        self._action_group.add_action(self._mute_action)

        self.insert_action_group("vplayer", self._action_group)

    def _setup_context_menu(self) -> None:
        menu = Gio.Menu()

        loop_section = Gio.Menu()
        loop_section.append("Loop", "vplayer.loop")
        menu.append_section(None, loop_section)

        playback_section = Gio.Menu()
        playback_section.append("Play / Pause", "vplayer.play-pause")
        playback_section.append("Restart", "vplayer.restart")
        playback_section.append("Mute", "vplayer.mute")
        menu.append_section(None, playback_section)

        self._context_popover = Gtk.PopoverMenu.new_from_model(menu)
        self._context_popover.set_parent(self)
        self._context_popover.set_has_arrow(False)

        right_click = Gtk.GestureClick.new()
        right_click.set_button(Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", self._on_right_click)
        self.add_controller(right_click)

    def _on_right_click(
        self, _gesture: Gtk.GestureClick, _n_press: int, x: float, y: float
    ) -> None:
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        self._context_popover.set_pointing_to(rect)
        self._context_popover.popup()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._video_picture = Gtk.Picture()
        self._video_picture.set_hexpand(True)
        self._video_picture.set_vexpand(True)
        self._video_picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._video_picture.set_can_shrink(True)

        left_click = Gtk.GestureClick.new()
        left_click.set_button(Gdk.BUTTON_PRIMARY)
        left_click.connect("pressed", lambda *_: self.toggle_play_pause())
        self._video_picture.add_controller(left_click)

        self.append(self._video_picture)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.set_margin_top(6)
        bar.set_margin_bottom(8)
        bar.set_margin_start(12)
        bar.set_margin_end(12)

        self._play_btn = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        self._play_btn.set_tooltip_text("Play / Pause (Space)")
        self._play_btn.add_css_class("flat")
        self._play_btn.connect("clicked", lambda *_: self.toggle_play_pause())
        bar.append(self._play_btn)

        self._pos_label = Gtk.Label(label="0:00")
        self._pos_label.add_css_class("numeric")
        self._pos_label.set_width_chars(6)
        bar.append(self._pos_label)

        self._seek_adjustment = Gtk.Adjustment(
            value=0.0, lower=0.0, upper=1.0, step_increment=1.0, page_increment=5.0
        )
        self._seek_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self._seek_adjustment,
        )
        self._seek_scale.set_draw_value(False)
        self._seek_scale.set_hexpand(True)
        self._seek_scale.connect("change-value", self._on_seek_change_value)
        bar.append(self._seek_scale)

        self._dur_label = Gtk.Label(label="0:00")
        self._dur_label.add_css_class("numeric")
        self._dur_label.set_width_chars(6)
        bar.append(self._dur_label)

        self._loop_btn = Gtk.ToggleButton()
        self._loop_btn.set_icon_name("media-playlist-repeat-song-symbolic")
        self._loop_btn.set_tooltip_text("Loop video (L or right-click)")
        self._loop_btn.add_css_class("flat")
        self._loop_btn.connect("toggled", self._on_loop_btn_toggled)
        bar.append(self._loop_btn)

        self._mute_btn = Gtk.Button.new_from_icon_name("audio-volume-high-symbolic")
        self._mute_btn.set_tooltip_text("Mute (M)")
        self._mute_btn.add_css_class("flat")
        self._mute_btn.connect("clicked", lambda *_: self.toggle_mute())
        bar.append(self._mute_btn)

        self._vol_adjustment = Gtk.Adjustment(
            value=1.0, lower=0.0, upper=5.0, step_increment=0.1, page_increment=0.25
        )
        self._vol_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self._vol_adjustment,
        )
        self._vol_scale.set_draw_value(False)
        self._vol_scale.set_size_request(90, -1)
        self._vol_scale.connect("value-changed", self._on_volume_changed)
        bar.append(self._vol_scale)

        self.append(bar)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def loop_enabled(self) -> bool:
        return self._loop_enabled

    def set_loop(self, enabled: bool) -> None:
        self._loop_action.change_state(GLib.Variant.new_boolean(bool(enabled)))

    def toggle_loop(self) -> None:
        self.set_loop(not self._loop_enabled)

    def toggle_mute(self) -> None:
        self._mute_action.change_state(GLib.Variant.new_boolean(not self._is_muted))

    def load_file(self, path: Path, autoplay: bool = True) -> None:
        self.cleanup()
        self._path = path
        self._duration_sec = 0.0
        self._video_picture.set_paintable(None)
        self._pos_label.set_text("0:00")
        self._dur_label.set_text("0:00")
        self._seek_adjustment.set_upper(1.0)
        self._seek_adjustment.set_value(0.0)

        player = MpvPlayer(
            video=True,
            audio_output=self._audio_output,
            on_video_frame=self._schedule_video_render,
        )
        player.set_loop(self._loop_enabled)
        player.set_volume(self._vol_adjustment.get_value() * 100.0)
        player.set_mute(self._is_muted)
        player.set_paused(not autoplay)
        player.load_file(path)

        self._player = player
        self._is_playing = autoplay
        self._update_play_button()

        self._timer_id = GLib.timeout_add(150, self._on_position_tick)

    def play(self) -> None:
        if self._player is None:
            return
        if self._player.is_eof_reached():
            self._player.seek_absolute(0.0)
        self._player.set_paused(False)
        self._is_playing = True
        self._update_play_button()

    def pause(self) -> None:
        if self._player is None:
            return
        self._player.set_paused(True)
        self._is_playing = False
        self._update_play_button()

    def toggle_play_pause(self) -> None:
        if self._is_playing:
            self.pause()
        else:
            self.play()

    def restart(self) -> None:
        if self._player is None:
            return
        self._player.seek_absolute(0.0)
        self._player.set_paused(False)
        self._is_playing = True
        self._update_play_button()

    def seek_relative(self, delta_seconds: float) -> None:
        if self._player is None:
            return
        self._player.seek_relative(delta_seconds)

    def cleanup(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        if self._player is not None:
            self._player.destroy()
            self._player = None
        self._video_picture.set_paintable(None)
        self._is_playing = False
        self._update_play_button()

    # ------------------------------------------------------------------
    # Frame Rendering
    # ------------------------------------------------------------------

    def _schedule_video_render(self) -> None:
        with self._render_lock:
            if self._render_scheduled:
                return
            self._render_scheduled = True
        GLib.idle_add(self._render_video_frame)

    def _render_video_frame(self) -> bool:
        with self._render_lock:
            self._render_scheduled = False

        if self._player is None:
            return False

        # Target the video's native aspect ratio capped to widget size or 1280x720
        vw = self._player.get_property_int("dwidth", default=0)
        vh = self._player.get_property_int("dheight", default=0)
        if vw <= 0 or vh <= 0:
            vw = max(320, self._video_picture.get_width())
            vh = max(180, self._video_picture.get_height())
        else:
            max_w = max(640, self._video_picture.get_width() or 1280)
            max_h = max(360, self._video_picture.get_height() or 720)
            scale = min(1.0, max_w / vw, max_h / vh)
            vw = max(2, int(vw * scale))
            vh = max(2, int(vh * scale))

        raw = self._player.render_sw_frame(vw, vh)
        if raw is not None:
            texture = Gdk.MemoryTexture.new(
                vw,
                vh,
                Gdk.MemoryFormat.B8G8R8A8,
                GLib.Bytes.new(raw),
                vw * 4,
            )
            self._video_picture.set_paintable(texture)

        return False

    # ------------------------------------------------------------------
    # Signal Handlers
    # ------------------------------------------------------------------

    def _on_loop_change_state(
        self, action: Gio.SimpleAction, value: GLib.Variant
    ) -> None:
        enabled = value.get_boolean()
        self._loop_enabled = enabled
        action.set_state(value)
        if self._player is not None:
            self._player.set_loop(enabled)
            if enabled and self._player.is_eof_reached():
                self.restart()
        if self._loop_btn.get_active() != enabled:
            self._syncing_loop_btn = True
            self._loop_btn.set_active(enabled)
            self._syncing_loop_btn = False

    def _on_loop_btn_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._syncing_loop_btn:
            return
        self.set_loop(button.get_active())

    def _on_mute_change_state(
        self, action: Gio.SimpleAction, value: GLib.Variant
    ) -> None:
        muted = value.get_boolean()
        self._is_muted = muted
        action.set_state(value)
        if self._player is not None:
            self._player.set_mute(muted)
        self._update_volume_icon()

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        vol = scale.get_value()
        if self._player is not None:
            self._player.set_volume(vol * 100.0)
        if vol > 0 and self._is_muted:
            self._mute_action.change_state(GLib.Variant.new_boolean(False))
        self._update_volume_icon()

    def _on_seek_change_value(
        self, _scale: Gtk.Scale, _scroll_type: Gtk.ScrollType, value: float
    ) -> bool:
        if self._player is None or self._duration_sec <= 0:
            return False
        clamped = max(0.0, min(value, self._duration_sec))
        self._player.seek_absolute(clamped)
        self._pos_label.set_text(format_seconds(clamped))
        return False

    def _on_position_tick(self) -> bool:
        if self._player is None:
            return False

        dur = self._player.get_duration()
        if dur > 0:
            self._duration_sec = dur
            if abs(self._seek_adjustment.get_upper() - dur) > 0.1:
                self._seek_adjustment.set_upper(dur)
            self._dur_label.set_text(format_seconds(dur))

        pos = self._player.get_position()
        if pos >= 0:
            self._pos_label.set_text(format_seconds(pos))
            self._seek_adjustment.set_value(min(pos, self._seek_adjustment.get_upper()))

        paused = self._player.is_paused() or self._player.is_eof_reached()
        if paused != (not self._is_playing):
            self._is_playing = not paused
            self._update_play_button()

        return True

    def _update_play_button(self) -> None:
        icon = (
            "media-playback-pause-symbolic"
            if self._is_playing
            else "media-playback-start-symbolic"
        )
        self._play_btn.set_icon_name(icon)

    def _update_volume_icon(self) -> None:
        vol = self._vol_adjustment.get_value()
        if self._is_muted or vol <= 0.001:
            icon = "audio-volume-muted-symbolic"
        elif vol < 0.35:
            icon = "audio-volume-low-symbolic"
        elif vol < 0.7:
            icon = "audio-volume-medium-symbolic"
        else:
            icon = "audio-volume-high-symbolic"
        self._mute_btn.set_icon_name(icon)
