"""Audio player viewer powered by libmpv with right-click Loop checkbox menu."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk

from ..mpv_backend import MpvPlayer


def format_seconds(seconds: float) -> str:
    """Format seconds as M:SS or H:MM:SS."""
    if seconds < 0:
        return "0:00"
    total_sec = int(seconds)
    hours, rem = divmod(total_sec, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class AudioViewer(Gtk.Box):
    """Universal audio player with right-click Loop checkbox menu."""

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
        self._metadata_loaded: bool = False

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

        self.insert_action_group("player", self._action_group)

    def _setup_context_menu(self) -> None:
        menu = Gio.Menu()

        # Primary section: Loop checkbox (stateful boolean action renders a checkmark)
        loop_section = Gio.Menu()
        loop_section.append("Loop", "player.loop")
        menu.append_section(None, loop_section)

        # Playback section
        playback_section = Gio.Menu()
        playback_section.append("Play / Pause", "player.play-pause")
        playback_section.append("Restart", "player.restart")
        playback_section.append("Mute", "player.mute")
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
        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        center.set_valign(Gtk.Align.CENTER)
        center.set_halign(Gtk.Align.CENTER)
        center.set_vexpand(True)
        center.set_hexpand(True)
        center.set_margin_top(24)
        center.set_margin_bottom(24)
        center.set_margin_start(32)
        center.set_margin_end(32)

        # Icon card
        cover_frame = Gtk.Frame()
        cover_frame.set_size_request(200, 200)
        cover_frame.set_halign(Gtk.Align.CENTER)
        cover_frame.add_css_class("card")

        cover_icon = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        cover_icon.set_pixel_size(92)
        cover_icon.set_opacity(0.7)
        cover_frame.set_child(cover_icon)
        center.append(cover_frame)

        # Track metadata
        self._title_label = Gtk.Label(label="")
        self._title_label.add_css_class("title-2")
        self._title_label.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        self._title_label.set_max_width_chars(48)
        center.append(self._title_label)

        self._subtitle_label = Gtk.Label(label="")
        self._subtitle_label.add_css_class("dim-label")
        self._subtitle_label.set_ellipsize(3)
        self._subtitle_label.set_max_width_chars(56)
        center.append(self._subtitle_label)

        # Loop status badge
        self._loop_badge = Gtk.Label(label="Loop: ON (right-click to uncheck)")
        self._loop_badge.add_css_class("caption")
        self._loop_badge.add_css_class("accent")
        self._loop_badge.set_visible(False)
        center.append(self._loop_badge)

        # Seek bar + time labels
        seek_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        seek_box.set_size_request(440, -1)
        seek_box.set_halign(Gtk.Align.CENTER)

        self._pos_label = Gtk.Label(label="0:00")
        self._pos_label.add_css_class("numeric")
        self._pos_label.set_width_chars(6)
        seek_box.append(self._pos_label)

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
        seek_box.append(self._seek_scale)

        self._dur_label = Gtk.Label(label="0:00")
        self._dur_label.add_css_class("numeric")
        self._dur_label.set_width_chars(6)
        seek_box.append(self._dur_label)

        center.append(seek_box)

        # Transport controls
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        controls.set_halign(Gtk.Align.CENTER)

        restart_btn = Gtk.Button.new_from_icon_name("media-skip-backward-symbolic")
        restart_btn.set_tooltip_text("Restart")
        restart_btn.add_css_class("circular")
        restart_btn.connect("clicked", lambda *_: self.restart())
        controls.append(restart_btn)

        self._play_btn = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        self._play_btn.set_tooltip_text("Play / Pause (Space)")
        self._play_btn.add_css_class("suggested-action")
        self._play_btn.add_css_class("circular")
        self._play_btn.set_size_request(48, 48)
        self._play_btn.connect("clicked", lambda *_: self.toggle_play_pause())
        controls.append(self._play_btn)

        self._loop_btn = Gtk.ToggleButton()
        self._loop_btn.set_icon_name("media-playlist-repeat-song-symbolic")
        self._loop_btn.set_tooltip_text("Loop audio (L or right-click)")
        self._loop_btn.add_css_class("circular")
        self._loop_btn.connect("toggled", self._on_loop_btn_toggled)
        controls.append(self._loop_btn)

        center.append(controls)

        # Volume row
        vol_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vol_box.set_halign(Gtk.Align.CENTER)
        vol_box.set_size_request(240, -1)

        self._mute_btn = Gtk.Button.new_from_icon_name("audio-volume-high-symbolic")
        self._mute_btn.set_tooltip_text("Mute (M)")
        self._mute_btn.add_css_class("flat")
        self._mute_btn.connect("clicked", lambda *_: self.toggle_mute())
        vol_box.append(self._mute_btn)

        self._vol_adjustment = Gtk.Adjustment(
            value=1.0, lower=0.0, upper=5.0, step_increment=0.1, page_increment=0.25
        )
        self._vol_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self._vol_adjustment,
        )
        self._vol_scale.set_draw_value(False)
        self._vol_scale.set_hexpand(True)
        self._vol_scale.connect("value-changed", self._on_volume_changed)
        vol_box.append(self._vol_scale)

        self._vol_label = Gtk.Label(label="100%")
        self._vol_label.add_css_class("numeric")
        self._vol_label.add_css_class("caption")
        self._vol_label.set_width_chars(5)
        vol_box.append(self._vol_label)

        center.append(vol_box)

        hint = Gtk.Label(label="Right-click anywhere to toggle Loop")
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        center.append(hint)

        self.append(center)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def loop_enabled(self) -> bool:
        return self._loop_enabled

    def set_loop(self, enabled: bool) -> None:
        """Enable or disable audio looping."""
        self._loop_action.change_state(GLib.Variant.new_boolean(bool(enabled)))

    def toggle_loop(self) -> None:
        self.set_loop(not self._loop_enabled)

    def toggle_mute(self) -> None:
        self._mute_action.change_state(GLib.Variant.new_boolean(not self._is_muted))

    def load_file(self, path: Path, autoplay: bool = True) -> None:
        """Load and optionally start playing an audio file."""
        self.cleanup()
        self._path = path
        self._duration_sec = 0.0
        self._metadata_loaded = False

        self._title_label.set_text(path.stem)
        self._subtitle_label.set_text(path.name)
        self._pos_label.set_text("0:00")
        self._dur_label.set_text("0:00")
        self._seek_adjustment.set_upper(1.0)
        self._seek_adjustment.set_value(0.0)

        player = MpvPlayer(video=False, audio_output=self._audio_output)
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
        self._is_playing = False
        self._update_play_button()

    # ------------------------------------------------------------------
    # Signal Handlers
    # ------------------------------------------------------------------

    def _on_loop_change_state(
        self, action: Gio.SimpleAction, value: GLib.Variant
    ) -> None:
        enabled = value.get_boolean()
        self._loop_enabled = enabled
        action.set_state(value)
        self._loop_badge.set_visible(enabled)

        if self._player is not None:
            self._player.set_loop(enabled)
            # If user enables loop while already paused at EOF, restart immediately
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
        self._vol_label.set_text(f"{int(round(vol * 100))}%")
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

            if not self._metadata_loaded:
                self._load_metadata()
                self._metadata_loaded = True

        pos = self._player.get_position()
        if pos >= 0:
            self._pos_label.set_text(format_seconds(pos))
            self._seek_adjustment.set_value(min(pos, self._seek_adjustment.get_upper()))

        paused = self._player.is_paused() or self._player.is_eof_reached()
        if paused != (not self._is_playing):
            self._is_playing = not paused
            self._update_play_button()

        return True

    def _load_metadata(self) -> None:
        if self._player is None or self._path is None:
            return
        title = self._player.get_property_str("metadata/by-key/title")
        if title:
            self._title_label.set_text(title)
        parts: list[str] = []
        artist = self._player.get_property_str("metadata/by-key/artist")
        album = self._player.get_property_str("metadata/by-key/album")
        if artist:
            parts.append(artist)
        if album:
            parts.append(album)
        if parts:
            self._subtitle_label.set_text(" — ".join(parts))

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
