"""File type detection and supported MIME type registry."""

from __future__ import annotations

import mimetypes
from enum import Enum
from pathlib import Path


class FileKind(Enum):
    AUDIO = "audio"
    VIDEO = "video"
    IMAGE = "image"
    PDF = "pdf"
    TEXT = "text"
    UNSUPPORTED = "unsupported"


AUDIO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac",
    ".wma", ".aiff", ".aif", ".aifc", ".alac", ".ape", ".wv", ".mka",
    ".amr", ".ac3", ".dts", ".mid", ".midi", ".mp2", ".spx", ".caf",
})

VIDEO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".ogv", ".flv",
    ".wmv", ".mpg", ".mpeg", ".ts", ".m2ts", ".3gp", ".vob",
})

IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico",
    ".tif", ".tiff", ".avif", ".jxl", ".ppm", ".pgm", ".pbm", ".pnm",
    ".xbm", ".xpm", ".tga", ".qoi",
})

PDF_EXTENSIONS: frozenset[str] = frozenset({
    ".pdf",
})

TEXT_EXTENSIONS: frozenset[str] = frozenset({
    ".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv",
    ".json", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".xml", ".html", ".htm", ".css", ".scss", ".less",
    ".py", ".pyi", ".rs", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".go", ".java", ".kt",
    ".rb", ".php", ".lua", ".sh", ".bash", ".zsh", ".fish", ".sql",
    ".dockerfile", ".gitignore", ".env", ".desktop", ".service",
})

AUDIO_MIME_TYPES: tuple[str, ...] = (
    "audio/mpeg",
    "audio/mp3",
    "audio/x-wav",
    "audio/wav",
    "audio/vnd.wave",
    "audio/flac",
    "audio/x-flac",
    "audio/ogg",
    "audio/vorbis",
    "audio/opus",
    "audio/x-opus+ogg",
    "audio/mp4",
    "audio/x-m4a",
    "audio/aac",
    "audio/x-aac",
    "audio/x-ms-wma",
    "audio/aiff",
    "audio/x-aiff",
    "audio/x-matroska",
    "audio/webm",
    "audio/x-ape",
    "audio/x-wavpack",
    "audio/amr",
    "audio/ac3",
    "audio/x-mp2",
    "audio/speex",
)

VIDEO_MIME_TYPES: tuple[str, ...] = (
    "video/mp4",
    "video/x-m4v",
    "video/x-matroska",
    "video/webm",
    "video/x-msvideo",
    "video/quicktime",
    "video/ogg",
    "video/x-flv",
    "video/x-ms-wmv",
    "video/mpeg",
    "video/mp2t",
    "video/3gpp",
)

IMAGE_MIME_TYPES: tuple[str, ...] = (
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/bmp",
    "image/svg+xml",
    "image/x-icon",
    "image/vnd.microsoft.icon",
    "image/tiff",
    "image/avif",
    "image/jxl",
)

PDF_MIME_TYPES: tuple[str, ...] = (
    "application/pdf",
)

TEXT_MIME_TYPES: tuple[str, ...] = (
    "text/plain",
    "text/markdown",
    "text/csv",
    "text/tab-separated-values",
    "text/html",
    "text/css",
    "text/xml",
    "text/x-python",
    "text/x-shellscript",
    "text/x-csrc",
    "text/x-chdr",
    "text/x-c++src",
    "text/x-c++hdr",
    "text/rust",
    "text/javascript",
    "application/json",
    "application/x-yaml",
    "application/toml",
    "application/xml",
)

ALL_SUPPORTED_MIME_TYPES: tuple[str, ...] = (
    AUDIO_MIME_TYPES
    + VIDEO_MIME_TYPES
    + IMAGE_MIME_TYPES
    + PDF_MIME_TYPES
    + TEXT_MIME_TYPES
)

_EXT_TO_KIND: dict[str, FileKind] = {}
for _ext in AUDIO_EXTENSIONS:
    _EXT_TO_KIND[_ext] = FileKind.AUDIO
for _ext in VIDEO_EXTENSIONS:
    _EXT_TO_KIND[_ext] = FileKind.VIDEO
for _ext in IMAGE_EXTENSIONS:
    _EXT_TO_KIND[_ext] = FileKind.IMAGE
for _ext in PDF_EXTENSIONS:
    _EXT_TO_KIND[_ext] = FileKind.PDF
for _ext in TEXT_EXTENSIONS:
    _EXT_TO_KIND[_ext] = FileKind.TEXT


def detect_file_kind(path: Path) -> FileKind:
    """Determine the viewer kind for a given file path."""
    suffix = path.suffix.lower()
    if suffix in _EXT_TO_KIND:
        return _EXT_TO_KIND[suffix]

    # Special extensionless text files
    name_lower = path.name.lower()
    if name_lower in {"readme", "license", "makefile", "dockerfile", "changelog"}:
        return FileKind.TEXT

    mime_type, _ = mimetypes.guess_type(str(path))
    if mime_type:
        if mime_type == "application/pdf":
            return FileKind.PDF
        if mime_type.startswith("audio/"):
            return FileKind.AUDIO
        if mime_type.startswith("video/"):
            return FileKind.VIDEO
        if mime_type.startswith("image/"):
            return FileKind.IMAGE
        if mime_type.startswith("text/") or mime_type in {
            "application/json",
            "application/xml",
            "application/x-yaml",
            "application/toml",
            "application/javascript",
        }:
            return FileKind.TEXT

    # Fallback: check if a small prefix looks like UTF-8 text (no NUL bytes)
    try:
        if path.is_file() and path.stat().st_size <= 2 * 1024 * 1024:
            sample = path.read_bytes()[:4096]
            if sample and b"\x00" not in sample:
                sample.decode("utf-8")
                return FileKind.TEXT
    except (OSError, UnicodeDecodeError):
        pass

    return FileKind.UNSUPPORTED


def is_supported_file(path: Path) -> bool:
    """Return True if FileCastr can open the file."""
    return detect_file_kind(path) != FileKind.UNSUPPORTED


def icon_name_for_kind(kind: FileKind) -> str:
    """Return a Freedesktop symbolic icon name for a file kind."""
    return {
        FileKind.AUDIO: "audio-x-generic-symbolic",
        FileKind.VIDEO: "video-x-generic-symbolic",
        FileKind.IMAGE: "image-x-generic-symbolic",
        FileKind.PDF: "x-office-document-symbolic",
        FileKind.TEXT: "text-x-generic-symbolic",
        FileKind.UNSUPPORTED: "dialog-question-symbolic",
    }[kind]
