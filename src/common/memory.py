"""
Give freed memory back to the OS.

A QR scan renders pages at 300 DPI and builds several large numpy images per
page. Python frees them, but glibc keeps the pages in its arenas, so a worker
that read a few scans sits at 300+ MB doing nothing. Trimming after each job
returns that memory; on a small server it decides whether the stack fits.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import gc
import logging

logger = logging.getLogger(__name__)

_libc = None
_path = ctypes.util.find_library("c")
if _path:
    try:
        _libc = ctypes.CDLL(_path)
        _libc.malloc_trim  # noqa: B018 - glibc only; musl and macOS have none
    except (OSError, AttributeError):
        _libc = None


def release_memory() -> None:
    gc.collect()
    if _libc is not None:
        _libc.malloc_trim(0)
