"""Automated verification suite for FileCastr (no visible window opened)."""

from __future__ import annotations

import math
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from filecastr.formats import FileKind, detect_file_kind
from filecastr.viewers import AudioViewer, ImageViewer, PdfViewer, TextViewer, VideoViewer


def _make_wav(path: Path, duration_sec: float = 0.25, rate: int = 16000) -> None:
    n_frames = int(duration_sec * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(8000 * math.sin(2 * math.pi * 440 * i / rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def _make_png(path: Path) -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 48)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(0.2, 0.5, 0.8)
    ctx.paint()
    surface.write_to_png(str(path))


def _make_pdf(path: Path) -> None:
    surface = cairo.PDFSurface(str(path), 300, 400)
    ctx = cairo.Context(surface)
    for page_num in (1, 2):
        ctx.set_source_rgb(0.1, 0.1, 0.1)
        ctx.select_font_face("Sans")
        ctx.set_font_size(24)
        ctx.move_to(40, 80)
        ctx.show_text(f"FileCastr PDF Page {page_num}")
        ctx.show_page()
    surface.finish()


def _pump(seconds: float) -> None:
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.01)


def test_format_detection(tmpdir: Path) -> None:
    cases = {
        "track.mp3": FileKind.AUDIO,
        "sound.wav": FileKind.AUDIO,
        "lossless.flac": FileKind.AUDIO,
        "voice.opus": FileKind.AUDIO,
        "clip.mp4": FileKind.VIDEO,
        "movie.mkv": FileKind.VIDEO,
        "photo.png": FileKind.IMAGE,
        "pic.webp": FileKind.IMAGE,
        "anim.gif": FileKind.IMAGE,
        "doc.pdf": FileKind.PDF,
        "notes.md": FileKind.TEXT,
        "script.py": FileKind.TEXT,
    }
    for name, expected in cases.items():
        p = tmpdir / name
        p.write_bytes(b"")
        got = detect_file_kind(p)
        assert got == expected, f"{name}: expected {expected}, got {got}"

    binary = tmpdir / "blob.bin"
    binary.write_bytes(b"\x00\x01\x02\xff\xfe")
    assert detect_file_kind(binary) == FileKind.UNSUPPORTED
    print("[PASS] Format detection")


def test_audio_loop(tmpdir: Path) -> None:
    wav_path = tmpdir / "tone.wav"
    _make_wav(wav_path, duration_sec=0.25)

    viewer = AudioViewer(audio_output="null")
    viewer.load_file(wav_path, autoplay=True)
    assert viewer._player is not None

    # Verify right-click menu Loop action exists and starts unchecked
    loop_action = viewer._action_group.lookup_action("loop")
    assert loop_action is not None, "Missing player.loop action"
    assert loop_action.get_state().get_boolean() is False
    assert viewer._player.get_property_str("loop-file") == "no"

    # Enable Loop via the exact action bound to the right-click checkbox
    loop_action.change_state(GLib.Variant.new_boolean(True))
    assert viewer.loop_enabled is True
    assert viewer._player.get_property_str("loop-file") == "inf"

    # Let it play well past 3x the 0.25s duration — must NOT reach EOF or pause
    _pump(0.95)
    assert viewer._player.is_eof_reached() is False, "Should still be looping, not at EOF"
    assert viewer._player.is_paused() is False, "Should keep playing while loop is ON"

    # Now uncheck Loop via the action — must stop at EOF on the next cycle
    loop_action.change_state(GLib.Variant.new_boolean(False))
    assert viewer.loop_enabled is False
    assert viewer._player.get_property_str("loop-file") == "no"

    deadline = time.monotonic() + 2.0
    ctx = GLib.MainContext.default()
    while time.monotonic() < deadline and not viewer._player.is_eof_reached():
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.01)

    assert viewer._player.is_eof_reached() is True, "Expected EOF after loop is unchecked"
    _pump(0.2)
    assert viewer._is_playing is False, "Expected UI playback state stopped at EOF"

    # Re-checking Loop while at EOF should immediately restart playback
    loop_action.change_state(GLib.Variant.new_boolean(True))
    _pump(0.2)
    assert viewer._player.is_eof_reached() is False, "Expected EOF cleared when Loop re-enabled"
    assert viewer._is_playing is True, "Expected playback to resume when Loop re-enabled at EOF"

    viewer.cleanup()
    print("[PASS] AudioViewer right-click Loop checkbox (continuous loop + stop on uncheck + resume)")


def test_other_viewers(tmpdir: Path) -> None:
    png_path = tmpdir / "sample.png"
    _make_png(png_path)
    img_v = ImageViewer()
    img_v.load_file(png_path)
    assert img_v._pixbuf is not None
    img_v.zoom_by(1.5)
    img_v.rotate_90()
    img_v.reset_fit()
    img_v.cleanup()
    print("[PASS] ImageViewer")

    pdf_path = tmpdir / "sample.pdf"
    _make_pdf(pdf_path)
    pdf_v = PdfViewer()
    pdf_v.load_file(pdf_path)
    assert pdf_v._n_pages == 2
    assert pdf_v._page_index == 0
    pdf_v.next_page()
    assert pdf_v._page_index == 1
    pdf_v.prev_page()
    assert pdf_v._page_index == 0
    pdf_v.cleanup()
    print("[PASS] PdfViewer")

    txt_path = tmpdir / "sample.txt"
    txt_path.write_text("Hello FileCastr\nLine 2\n", encoding="utf-8")
    txt_v = TextViewer()
    txt_v.load_file(txt_path)
    buf = txt_v._text_view.get_buffer()
    content = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
    assert "Hello FileCastr" in content
    txt_v.cleanup()
    print("[PASS] TextViewer")

    # Smoke-test VideoViewer instantiation & loop action
    vid_v = VideoViewer(audio_output="null")
    vloop = vid_v._action_group.lookup_action("loop")
    assert vloop is not None
    vloop.change_state(GLib.Variant.new_boolean(True))
    assert vid_v.loop_enabled is True
    vloop.change_state(GLib.Variant.new_boolean(False))
    assert vid_v.loop_enabled is False
    vid_v.cleanup()
    print("[PASS] VideoViewer loop action")


def main() -> int:
    Adw.init()
    with tempfile.TemporaryDirectory(prefix="filecastr_test_") as td:
        tmpdir = Path(td)
        test_format_detection(tmpdir)
        test_audio_loop(tmpdir)
        test_other_viewers(tmpdir)
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
