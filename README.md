# FileCastr

Universal file viewer and media player built with **Python**, **GTK4 / libadwaita**, **libmpv**, and **Poppler**.

## Features

- **Audio Player (libmpv):** Plays MP3, WAV, FLAC, OGG, Opus, M4A, AAC, WMA, AIFF, and more.
  - **Right-click → Loop:** Checkable context menu option that loops the audio continuously until unchecked (also toggleable via `L` or the toolbar button).
  - Seek bar, volume/mute controls, track metadata display, and restart button.
- **Video Player (libmpv):** Plays MP4, MKV, WebM, AVI, MOV, OGV, etc., with the same right-click **Loop** checkbox menu.
- **Image Viewer:** Supports PNG, JPEG, WebP, animated GIF, BMP, SVG, TIFF, AVIF, etc., with zoom, fit-to-window, and 90° rotation.
- **PDF Viewer (Poppler + Cairo):** HiDPI page rendering, page navigation, and zoom controls.
- **Text & Code Viewer:** Read-only monospace viewer with word-wrap toggle for plain text, Markdown, JSON, YAML, TOML, and source code.
- **Collapsible File Sidebar:** Browse folders and switch between adjacent compatible files (`Alt+Left` / `Alt+Right`, toggle sidebar with `F9` or `Ctrl+B`).
- **Drag & Drop:** Drop any compatible file directly onto the window.

## Installation & Default File Opener

```bash
./scripts/install.sh
```

This installs `~/.local/bin/filecastr`, registers `~/.local/share/applications/filecastr.desktop`, backs up `~/.config/mimeapps.list`, and sets FileCastr as the default opener for all 69 supported MIME types via `xdg-mime`.

## Verification

```bash
python3 tests/test_filecastr.py
```
