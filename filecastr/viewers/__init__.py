"""File viewers for FileCastr."""

from .audio import AudioViewer
from .video import VideoViewer
from .image import ImageViewer
from .pdf import PdfViewer
from .text import TextViewer

__all__ = [
    "AudioViewer",
    "VideoViewer",
    "ImageViewer",
    "PdfViewer",
    "TextViewer",
]
