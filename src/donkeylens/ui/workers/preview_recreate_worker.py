"""Background worker that rebuilds the cached preview of a single image."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ...utils.preview_cache import encode_preview, write_preview
from ...utils.preview_render import render_preview
from ...utils.thumb_crypto import ThumbCrypto

_log = logging.getLogger(__name__)


class PreviewRecreateWorker(QThread):
    """Render one image and replace its cached preview.

    The existing preview is only replaced once the new one is complete.
    """

    completed = Signal(str)      # source path
    failed = Signal(str, str)    # source path, error message
    canceled = Signal(str)       # source path

    def __init__(
        self,
        path: str,
        cache_path: Path,
        cache_dir: Path,
        target_long_edge: int,
        *,
        pixel_count: int | None = None,
        key: str = "",
    ) -> None:
        super().__init__()
        self._path = path
        self._cache_path = cache_path
        self._cache_dir = cache_dir
        self._target = target_long_edge
        self._pixel_count = pixel_count
        self._key = key
        self._write_lock = threading.Lock()
        self._canceled = False

    def cancel(self) -> None:
        """Discard the result; once this returns, nothing more is written."""
        with self._write_lock:
            self._canceled = True

    def run(self) -> None:
        try:
            data = encode_preview(
                render_preview(
                    self._path, self._target, known_pixel_count=self._pixel_count
                )
            )
            with self._write_lock:
                if not self._canceled:
                    write_preview(
                        data, self._cache_path, ThumbCrypto(self._key, self._cache_dir)
                    )
                canceled = self._canceled
        except Exception as exc:  # noqa: BLE001 — decoders raise their own exception types
            _log.warning("Recreating the preview failed for %r: %s", self._path, exc)
            self.failed.emit(self._path, str(exc) or type(exc).__name__)
            return
        if canceled:
            self.canceled.emit(self._path)
        else:
            self.completed.emit(self._path)
