"""Main application window with dynamic viewers and collapsible file browser sidebar."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_NAME
from .formats import FileKind, detect_file_kind, icon_name_for_kind, is_supported_file
from .viewers import AudioViewer, ImageViewer, PdfViewer, TextViewer, VideoViewer


class FileCastrWindow(Adw.ApplicationWindow):
    """Universal file viewer and media player window."""

    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application)
        self.set_title(APP_NAME)
        self.set_default_size(1000, 680)

        self._current_dir: Path | None = None
        self._current_file: Path | None = None
        self._current_kind: FileKind = FileKind.UNSUPPORTED
        self._dir_files: list[Path] = []
        self._sidebar_entries: list[tuple[Path, bool]] = []
        self._populating_sidebar: bool = False

        self._build_ui()
        self._setup_shortcuts()
        self._setup_drag_and_drop()

        self.connect("close-request", self._on_close_request)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._split_view = Adw.OverlaySplitView()
        self._split_view.set_show_sidebar(False)
        self._split_view.set_min_sidebar_width(240)
        self._split_view.set_max_sidebar_width(360)

        # ---- Sidebar ----
        sidebar_toolbar = Adw.ToolbarView()

        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_show_end_title_buttons(False)

        self._up_btn = Gtk.Button.new_from_icon_name("go-up-symbolic")
        self._up_btn.set_tooltip_text("Parent Folder")
        self._up_btn.connect("clicked", lambda *_: self._navigate_up())
        sidebar_header.pack_start(self._up_btn)

        self._dir_title = Adw.WindowTitle(title="Files", subtitle="")
        sidebar_header.set_title_widget(self._dir_title)
        sidebar_toolbar.add_top_bar(sidebar_header)

        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_vexpand(True)
        self._file_list = Gtk.ListBox()
        self._file_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._file_list.add_css_class("navigation-sidebar")
        self._file_list.connect("row-activated", self._on_sidebar_row_activated)
        sidebar_scroll.set_child(self._file_list)
        sidebar_toolbar.set_content(sidebar_scroll)

        self._split_view.set_sidebar(sidebar_toolbar)

        # ---- Main Content ----
        content_toolbar = Adw.ToolbarView()

        header = Adw.HeaderBar()

        self._sidebar_btn = Gtk.ToggleButton()
        self._sidebar_btn.set_icon_name("sidebar-show-symbolic")
        self._sidebar_btn.set_tooltip_text("Toggle File Sidebar (F9)")
        self._sidebar_btn.bind_property(
            "active",
            self._split_view,
            "show-sidebar",
            1,  # GObject.BindingFlags.BIDIRECTIONAL
        )
        header.pack_start(self._sidebar_btn)

        open_btn = Gtk.Button.new_from_icon_name("document-open-symbolic")
        open_btn.set_tooltip_text("Open File (Ctrl+O)")
        open_btn.connect("clicked", lambda *_: self._show_open_dialog())
        header.pack_start(open_btn)

        nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_box.add_css_class("linked")

        self._prev_file_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        self._prev_file_btn.set_tooltip_text("Previous File (Alt+Left)")
        self._prev_file_btn.set_sensitive(False)
        self._prev_file_btn.connect("clicked", lambda *_: self.open_adjacent(-1))
        nav_box.append(self._prev_file_btn)

        self._next_file_btn = Gtk.Button.new_from_icon_name("go-next-symbolic")
        self._next_file_btn.set_tooltip_text("Next File (Alt+Right)")
        self._next_file_btn.set_sensitive(False)
        self._next_file_btn.connect("clicked", lambda *_: self.open_adjacent(1))
        nav_box.append(self._next_file_btn)

        header.pack_start(nav_box)

        self._window_title = Adw.WindowTitle(title=APP_NAME, subtitle="")
        header.set_title_widget(self._window_title)

        content_toolbar.add_top_bar(header)

        # Viewer stack
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(120)

        empty_page = Adw.StatusPage()
        empty_page.set_icon_name("folder-music-symbolic")
        empty_page.set_title(APP_NAME)
        empty_page.set_description(
            "Open or drop any audio, video, image, PDF, or text file."
        )
        open_cta = Gtk.Button(label="Open File…")
        open_cta.add_css_class("suggested-action")
        open_cta.add_css_class("pill")
        open_cta.set_halign(Gtk.Align.CENTER)
        open_cta.connect("clicked", lambda *_: self._show_open_dialog())
        empty_page.set_child(open_cta)
        self._stack.add_named(empty_page, "empty")

        self._audio_viewer = AudioViewer()
        self._video_viewer = VideoViewer()
        self._image_viewer = ImageViewer()
        self._pdf_viewer = PdfViewer()
        self._text_viewer = TextViewer()

        self._stack.add_named(self._audio_viewer, "audio")
        self._stack.add_named(self._video_viewer, "video")
        self._stack.add_named(self._image_viewer, "image")
        self._stack.add_named(self._pdf_viewer, "pdf")
        self._stack.add_named(self._text_viewer, "text")

        self._unsupported_page = Adw.StatusPage()
        self._unsupported_page.set_icon_name("dialog-question-symbolic")
        self._unsupported_page.set_title("Unsupported File Format")
        self._unsupported_page.set_description("")
        self._stack.add_named(self._unsupported_page, "unsupported")

        self._stack.set_visible_child_name("empty")
        content_toolbar.set_content(self._stack)

        self._split_view.set_content(content_toolbar)
        self.set_content(self._split_view)

    def _setup_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _setup_drag_and_drop(self) -> None:
        drop_target = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop_target.connect("drop", self._on_drop_file)
        self.add_controller(drop_target)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def audio_viewer(self) -> AudioViewer:
        return self._audio_viewer

    @property
    def video_viewer(self) -> VideoViewer:
        return self._video_viewer

    def open_path(self, path: Path) -> None:
        """Open a file or browse a directory."""
        resolved = path.expanduser().resolve()
        if resolved.is_dir():
            self._load_directory(resolved)
            self._split_view.set_show_sidebar(True)
            self._window_title.set_title(resolved.name or str(resolved))
            self._window_title.set_subtitle(str(resolved))
            return

        if not resolved.exists():
            self._unsupported_page.set_title("File Not Found")
            self._unsupported_page.set_description(str(resolved))
            self._stack.set_visible_child_name("unsupported")
            return

        self._stop_active_viewer()

        parent = resolved.parent
        if self._current_dir != parent:
            self._load_directory(parent)

        self._current_file = resolved
        kind = detect_file_kind(resolved)
        self._current_kind = kind

        if kind == FileKind.AUDIO:
            self._stack.set_visible_child_name("audio")
            self._audio_viewer.load_file(resolved, autoplay=True)
        elif kind == FileKind.VIDEO:
            self._stack.set_visible_child_name("video")
            self._video_viewer.load_file(resolved, autoplay=True)
        elif kind == FileKind.IMAGE:
            self._stack.set_visible_child_name("image")
            self._image_viewer.load_file(resolved)
        elif kind == FileKind.PDF:
            self._stack.set_visible_child_name("pdf")
            self._pdf_viewer.load_file(resolved)
        elif kind == FileKind.TEXT:
            self._stack.set_visible_child_name("text")
            self._text_viewer.load_file(resolved)
        else:
            self._unsupported_page.set_title("Unsupported File Format")
            self._unsupported_page.set_description(resolved.name)
            self._stack.set_visible_child_name("unsupported")

        self._update_header_and_nav()
        self._select_current_in_sidebar()

    def open_adjacent(self, offset: int) -> None:
        """Open the previous (-1) or next (+1) supported file in the current folder."""
        if not self._dir_files or self._current_file is None:
            return
        try:
            idx = self._dir_files.index(self._current_file)
        except ValueError:
            return
        new_idx = (idx + offset) % len(self._dir_files)
        self.open_path(self._dir_files[new_idx])

    # ------------------------------------------------------------------
    # Directory & Sidebar
    # ------------------------------------------------------------------

    def _load_directory(self, directory: Path) -> None:
        self._current_dir = directory
        self._dir_title.set_title(directory.name or str(directory))
        self._dir_title.set_subtitle(str(directory))
        self._up_btn.set_sensitive(directory.parent != directory)

        dirs: list[Path] = []
        files: list[Path] = []
        try:
            for entry in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    dirs.append(entry)
                elif entry.is_file() and is_supported_file(entry):
                    files.append(entry)
        except OSError:
            pass

        self._dir_files = files
        self._sidebar_entries = [(d, True) for d in dirs] + [(f, False) for f in files]

        self._populating_sidebar = True
        while True:
            row = self._file_list.get_row_at_index(0)
            if row is None:
                break
            self._file_list.remove(row)

        for entry_path, is_dir in self._sidebar_entries:
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(8)
            box.set_margin_end(8)

            icon_name = (
                "folder-symbolic"
                if is_dir
                else icon_name_for_kind(detect_file_kind(entry_path))
            )
            icon = Gtk.Image.new_from_icon_name(icon_name)
            box.append(icon)

            label = Gtk.Label(label=entry_path.name)
            label.set_xalign(0.0)
            label.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
            label.set_hexpand(True)
            box.append(label)

            self._file_list.append(box)
        self._populating_sidebar = False

    def _select_current_in_sidebar(self) -> None:
        if self._current_file is None:
            return
        for idx, (entry_path, is_dir) in enumerate(self._sidebar_entries):
            if not is_dir and entry_path == self._current_file:
                row = self._file_list.get_row_at_index(idx)
                if row is not None:
                    self._populating_sidebar = True
                    self._file_list.select_row(row)
                    self._populating_sidebar = False
                break

    def _on_sidebar_row_activated(
        self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow
    ) -> None:
        if self._populating_sidebar:
            return
        idx = row.get_index()
        if 0 <= idx < len(self._sidebar_entries):
            entry_path, _is_dir = self._sidebar_entries[idx]
            self.open_path(entry_path)

    def _navigate_up(self) -> None:
        if self._current_dir is not None and self._current_dir.parent != self._current_dir:
            self._load_directory(self._current_dir.parent)

    def _update_header_and_nav(self) -> None:
        if self._current_file is None:
            self._window_title.set_title(APP_NAME)
            self._window_title.set_subtitle("")
            self._prev_file_btn.set_sensitive(False)
            self._next_file_btn.set_sensitive(False)
            return

        self._window_title.set_title(self._current_file.name)
        total = len(self._dir_files)
        if total > 1 and self._current_file in self._dir_files:
            pos = self._dir_files.index(self._current_file) + 1
            self._window_title.set_subtitle(
                f"{pos} of {total} • {self._current_file.parent.name}"
            )
            self._prev_file_btn.set_sensitive(True)
            self._next_file_btn.set_sensitive(True)
        else:
            self._window_title.set_subtitle(self._current_file.parent.name)
            self._prev_file_btn.set_sensitive(False)
            self._next_file_btn.set_sensitive(False)

    # ------------------------------------------------------------------
    # Dialogs, DnD, Shortcuts & Cleanup
    # ------------------------------------------------------------------

    def _show_open_dialog(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Open File")
        if self._current_dir is not None:
            dialog.set_initial_folder(Gio.File.new_for_path(str(self._current_dir)))
        dialog.open(self, None, self._on_open_dialog_finish)

    def _on_open_dialog_finish(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult
    ) -> None:
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        if gfile is not None and gfile.get_path():
            self.open_path(Path(gfile.get_path()))

    def _on_drop_file(
        self, _target: Gtk.DropTarget, value: Gio.File, _x: float, _y: float
    ) -> bool:
        if isinstance(value, Gio.File) and value.get_path():
            self.open_path(Path(value.get_path()))
            return True
        return False

    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)

        if ctrl and keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self._show_open_dialog()
            return True
        if ctrl and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.close()
            return True
        if keyval == Gdk.KEY_F9 or (ctrl and keyval in (Gdk.KEY_b, Gdk.KEY_B)):
            self._split_view.set_show_sidebar(not self._split_view.get_show_sidebar())
            return True
        if alt and keyval == Gdk.KEY_Left:
            self.open_adjacent(-1)
            return True
        if alt and keyval == Gdk.KEY_Right:
            self.open_adjacent(1)
            return True

        # Viewer-specific shortcuts
        if self._current_kind == FileKind.AUDIO:
            if keyval == Gdk.KEY_space:
                self._audio_viewer.toggle_play_pause()
                return True
            if keyval in (Gdk.KEY_l, Gdk.KEY_L):
                self._audio_viewer.toggle_loop()
                return True
            if keyval in (Gdk.KEY_m, Gdk.KEY_M):
                self._audio_viewer.toggle_mute()
                return True
            if keyval == Gdk.KEY_Left:
                self._audio_viewer.seek_relative(-5.0)
                return True
            if keyval == Gdk.KEY_Right:
                self._audio_viewer.seek_relative(5.0)
                return True

        elif self._current_kind == FileKind.VIDEO:
            if keyval == Gdk.KEY_space:
                self._video_viewer.toggle_play_pause()
                return True
            if keyval in (Gdk.KEY_l, Gdk.KEY_L):
                self._video_viewer.toggle_loop()
                return True
            if keyval in (Gdk.KEY_m, Gdk.KEY_M):
                self._video_viewer.toggle_mute()
                return True
            if keyval == Gdk.KEY_Left:
                self._video_viewer.seek_relative(-5.0)
                return True
            if keyval == Gdk.KEY_Right:
                self._video_viewer.seek_relative(5.0)
                return True

        elif self._current_kind == FileKind.IMAGE:
            if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self._image_viewer.zoom_by(1.25)
                return True
            if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self._image_viewer.zoom_by(0.8)
                return True
            if keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self._image_viewer.reset_fit()
                return True
            if keyval in (Gdk.KEY_r, Gdk.KEY_R):
                self._image_viewer.rotate_90()
                return True

        elif self._current_kind == FileKind.PDF:
            if keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Left):
                self._pdf_viewer.prev_page()
                return True
            if keyval in (Gdk.KEY_Page_Down, Gdk.KEY_Right):
                self._pdf_viewer.next_page()
                return True
            if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self._pdf_viewer.zoom_by(1.25)
                return True
            if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self._pdf_viewer.zoom_by(0.8)
                return True
            if keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self._pdf_viewer.reset_zoom()
                return True

        return False

    def _stop_active_viewer(self) -> None:
        self._audio_viewer.cleanup()
        self._video_viewer.cleanup()
        self._image_viewer.cleanup()
        self._pdf_viewer.cleanup()
        self._text_viewer.cleanup()

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        self._stop_active_viewer()
        return False
