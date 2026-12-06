"""Lightweight ctypes wrapper around libmpv.so.2 for audio and video playback."""

from __future__ import annotations

import ctypes
import locale
from ctypes import (
    CFUNCTYPE,
    POINTER,
    Structure,
    byref,
    c_char_p,
    c_double,
    c_int,
    c_int64,
    c_size_t,
    c_void_p,
    cast,
)
from pathlib import Path
from typing import Callable


# libmpv constants
MPV_FORMAT_STRING = 1
MPV_FORMAT_FLAG = 3
MPV_FORMAT_INT64 = 4
MPV_FORMAT_DOUBLE = 5

MPV_RENDER_PARAM_INVALID = 0
MPV_RENDER_PARAM_API_TYPE = 1
MPV_RENDER_PARAM_SW_SIZE = 17
MPV_RENDER_PARAM_SW_FORMAT = 18
MPV_RENDER_PARAM_SW_STRIDE = 19
MPV_RENDER_PARAM_SW_POINTER = 20

MPV_RENDER_UPDATE_FRAME = 1


class _MpvRenderParam(Structure):
    _fields_ = [
        ("type", c_int),
        ("data", c_void_p),
    ]


_UpdateCbType = CFUNCTYPE(None, c_void_p)


def _load_libmpv() -> ctypes.CDLL:
    lib = ctypes.CDLL("libmpv.so.2")

    lib.mpv_create.argtypes = []
    lib.mpv_create.restype = c_void_p

    lib.mpv_initialize.argtypes = [c_void_p]
    lib.mpv_initialize.restype = c_int

    lib.mpv_terminate_destroy.argtypes = [c_void_p]
    lib.mpv_terminate_destroy.restype = None

    lib.mpv_set_option_string.argtypes = [c_void_p, c_char_p, c_char_p]
    lib.mpv_set_option_string.restype = c_int

    lib.mpv_set_property_string.argtypes = [c_void_p, c_char_p, c_char_p]
    lib.mpv_set_property_string.restype = c_int

    lib.mpv_set_property.argtypes = [c_void_p, c_char_p, c_int, c_void_p]
    lib.mpv_set_property.restype = c_int

    lib.mpv_get_property.argtypes = [c_void_p, c_char_p, c_int, c_void_p]
    lib.mpv_get_property.restype = c_int

    lib.mpv_get_property_string.argtypes = [c_void_p, c_char_p]
    lib.mpv_get_property_string.restype = c_void_p

    lib.mpv_free.argtypes = [c_void_p]
    lib.mpv_free.restype = None

    lib.mpv_command.argtypes = [c_void_p, POINTER(c_char_p)]
    lib.mpv_command.restype = c_int

    lib.mpv_render_context_create.argtypes = [
        POINTER(c_void_p),
        c_void_p,
        POINTER(_MpvRenderParam),
    ]
    lib.mpv_render_context_create.restype = c_int

    lib.mpv_render_context_set_update_callback.argtypes = [
        c_void_p,
        _UpdateCbType,
        c_void_p,
    ]
    lib.mpv_render_context_set_update_callback.restype = None

    lib.mpv_render_context_update.argtypes = [c_void_p]
    lib.mpv_render_context_update.restype = ctypes.c_uint64

    lib.mpv_render_context_render.argtypes = [c_void_p, POINTER(_MpvRenderParam)]
    lib.mpv_render_context_render.restype = c_int

    lib.mpv_render_context_free.argtypes = [c_void_p]
    lib.mpv_render_context_free.restype = None

    return lib


_LIBMPV: ctypes.CDLL | None = None


def _get_lib() -> ctypes.CDLL:
    global _LIBMPV
    if _LIBMPV is None:
        _LIBMPV = _load_libmpv()
    return _LIBMPV


class MpvPlayer:
    """High-level wrapper over a libmpv instance."""

    def __init__(
        self,
        *,
        video: bool = False,
        audio_output: str | None = None,
        on_video_frame: Callable[[], None] | None = None,
    ) -> None:
        # libmpv requires LC_NUMERIC="C"
        locale.setlocale(locale.LC_NUMERIC, "C")
        self._lib = _get_lib()
        self._handle: c_void_p | None = self._lib.mpv_create()
        if not self._handle:
            raise RuntimeError("Failed to create libmpv handle")

        self._render_ctx: c_void_p | None = None
        self._update_cb_ref: _UpdateCbType | None = None
        self._on_video_frame = on_video_frame

        self._set_option("keep-open", "yes")
        self._set_option("keep-open-pause", "yes")
        self._set_option("loop-file", "no")
        self._set_option("volume-max", "1000")
        self._set_option("audio-display", "no")
        self._set_option("terminal", "no")
        self._set_option("input-default-bindings", "no")
        self._set_option("input-vo-keyboard", "no")
        if audio_output:
            self._set_option("ao", audio_output)

        if video:
            self._set_option("vo", "libmpv")
            self._set_option("hwdec", "no")
        else:
            self._set_option("vid", "no")
            self._set_option("vo", "null")

        rc = self._lib.mpv_initialize(self._handle)
        if rc < 0:
            self.destroy()
            raise RuntimeError(f"mpv_initialize failed with code {rc}")

        if video:
            self._init_sw_render_context()

    def _init_sw_render_context(self) -> None:
        assert self._handle is not None
        api_type = ctypes.create_string_buffer(b"sw")
        params = (_MpvRenderParam * 2)(
            _MpvRenderParam(MPV_RENDER_PARAM_API_TYPE, cast(api_type, c_void_p)),
            _MpvRenderParam(MPV_RENDER_PARAM_INVALID, None),
        )
        ctx = c_void_p()
        rc = self._lib.mpv_render_context_create(byref(ctx), self._handle, params)
        if rc < 0:
            raise RuntimeError(f"mpv_render_context_create(sw) failed with code {rc}")
        self._render_ctx = ctx

        if self._on_video_frame is not None:
            cb_fn = self._on_video_frame

            def _trampoline(_ctx: c_void_p) -> None:
                cb_fn()

            self._update_cb_ref = _UpdateCbType(_trampoline)
            self._lib.mpv_render_context_set_update_callback(
                self._render_ctx, self._update_cb_ref, None
            )

    def _set_option(self, name: str, value: str) -> None:
        if self._handle:
            self._lib.mpv_set_option_string(
                self._handle, name.encode("utf-8"), value.encode("utf-8")
            )

    def command(self, *args: str) -> int:
        if not self._handle:
            return -1
        c_args = (c_char_p * (len(args) + 1))(
            *(a.encode("utf-8") for a in args), None
        )
        return self._lib.mpv_command(self._handle, c_args)

    def load_file(self, path: Path) -> None:
        self.command("loadfile", str(path.resolve()), "replace")

    def set_property_str(self, name: str, value: str) -> None:
        if self._handle:
            self._lib.mpv_set_property_string(
                self._handle, name.encode("utf-8"), value.encode("utf-8")
            )

    def set_property_bool(self, name: str, value: bool) -> None:
        if self._handle:
            val = c_int(1 if value else 0)
            self._lib.mpv_set_property(
                self._handle, name.encode("utf-8"), MPV_FORMAT_FLAG, byref(val)
            )

    def set_property_double(self, name: str, value: float) -> None:
        if self._handle:
            val = c_double(value)
            self._lib.mpv_set_property(
                self._handle, name.encode("utf-8"), MPV_FORMAT_DOUBLE, byref(val)
            )

    def get_property_str(self, name: str) -> str | None:
        if not self._handle:
            return None
        ptr = self._lib.mpv_get_property_string(self._handle, name.encode("utf-8"))
        if not ptr:
            return None
        try:
            return ctypes.string_at(ptr).decode("utf-8", errors="replace")
        finally:
            self._lib.mpv_free(ptr)

    def get_property_bool(self, name: str, default: bool = False) -> bool:
        if not self._handle:
            return default
        val = c_int(0)
        rc = self._lib.mpv_get_property(
            self._handle, name.encode("utf-8"), MPV_FORMAT_FLAG, byref(val)
        )
        return bool(val.value) if rc == 0 else default

    def get_property_double(self, name: str, default: float = 0.0) -> float:
        if not self._handle:
            return default
        val = c_double(0.0)
        rc = self._lib.mpv_get_property(
            self._handle, name.encode("utf-8"), MPV_FORMAT_DOUBLE, byref(val)
        )
        return float(val.value) if rc == 0 else default

    def get_property_int(self, name: str, default: int = 0) -> int:
        if not self._handle:
            return default
        val = c_int64(0)
        rc = self._lib.mpv_get_property(
            self._handle, name.encode("utf-8"), MPV_FORMAT_INT64, byref(val)
        )
        return int(val.value) if rc == 0 else default

    def set_loop(self, enabled: bool) -> None:
        self.set_property_str("loop-file", "inf" if enabled else "no")

    def set_paused(self, paused: bool) -> None:
        self.set_property_bool("pause", paused)

    def is_paused(self) -> bool:
        return self.get_property_bool("pause", default=True)

    def is_eof_reached(self) -> bool:
        return self.get_property_bool("eof-reached", default=False)

    def set_volume(self, percent: float) -> None:
        self.set_property_double("volume", max(0.0, min(1000.0, percent)))

    def set_mute(self, muted: bool) -> None:
        self.set_property_bool("mute", muted)

    def seek_absolute(self, seconds: float) -> None:
        self.command("seek", f"{max(0.0, seconds):.3f}", "absolute")

    def seek_relative(self, delta_seconds: float) -> None:
        self.command("seek", f"{delta_seconds:.3f}", "relative")

    def get_position(self) -> float:
        return self.get_property_double("time-pos", default=0.0)

    def get_duration(self) -> float:
        return self.get_property_double("duration", default=0.0)

    def render_sw_frame(self, width: int, height: int) -> bytes | None:
        """Render the current video frame into a BGRA byte buffer."""
        if not self._render_ctx or width <= 0 or height <= 0:
            return None
        flags = self._lib.mpv_render_context_update(self._render_ctx)
        if not (flags & MPV_RENDER_UPDATE_FRAME):
            return None

        stride = c_size_t(width * 4)
        buf = (ctypes.c_ubyte * (width * height * 4))()
        size_arr = (c_int * 2)(width, height)
        fmt = ctypes.create_string_buffer(b"bgra")

        params = (_MpvRenderParam * 5)(
            _MpvRenderParam(MPV_RENDER_PARAM_SW_SIZE, cast(size_arr, c_void_p)),
            _MpvRenderParam(MPV_RENDER_PARAM_SW_FORMAT, cast(fmt, c_void_p)),
            _MpvRenderParam(MPV_RENDER_PARAM_SW_STRIDE, cast(byref(stride), c_void_p)),
            _MpvRenderParam(MPV_RENDER_PARAM_SW_POINTER, cast(buf, c_void_p)),
            _MpvRenderParam(MPV_RENDER_PARAM_INVALID, None),
        )
        rc = self._lib.mpv_render_context_render(self._render_ctx, params)
        if rc < 0:
            return None
        return bytes(buf)

    def destroy(self) -> None:
        if self._render_ctx:
            self._lib.mpv_render_context_free(self._render_ctx)
            self._render_ctx = None
            self._update_cb_ref = None
        if self._handle:
            self._lib.mpv_terminate_destroy(self._handle)
            self._handle = None
