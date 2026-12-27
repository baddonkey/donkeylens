"""Record window frames and the events the compositor draws around them."""

from __future__ import annotations

import json
import shutil
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PySide6.QtGui import QImage

from product_reel import config


class Recorder:
    """Stores each distinct frame once, plus a timeline of everything else.

    The clock counts only seconds that end up in the video. Cursor, zoom,
    captions and voice are kept as events and added later, so the look of the
    reel can change without filming the app again.
    """

    _WORKERS = 6
    _MAX_PENDING = 24  # about 800 MB of 4K frames

    def __init__(self, part: str = "all") -> None:
        """*part* names the recording; parts are joined in the finished video."""
        self.part = part
        self.clock = 0.0
        self._frames: list[tuple[float, int]] = []
        self._previous: QImage | None = None
        self._pool = ThreadPoolExecutor(self._WORKERS)
        self._pending = threading.Semaphore(self._MAX_PENDING)
        self._saves: list[Future[None]] = []
        self.dropped = 0
        self.events: dict[str, list[dict[str, Any]]] = {
            "cursor": [], "click": [], "camera": [], "chapter": [], "voice": [], "cut": [],
            "card": [], "frame": [], "keys": [],
        }

    @property
    def folder(self) -> Path:
        return config.CAPTURE_DIR / self.part

    def clear(self) -> None:
        """Drop an earlier recording of this part."""
        if self.folder.exists():
            shutil.rmtree(self.folder)
        self.folder.mkdir(parents=True)

    def log(self, kind: str, **values: Any) -> None:
        self.events[kind].append({"t": round(self.clock, 4), **values})

    def add(self, image: QImage) -> None:
        if self._previous is not None and image == self._previous:
            return
        if not self._pending.acquire(blocking=False):
            self.dropped += 1
            return
        self._previous = image
        number = len(self._frames)
        self._frames.append((round(self.clock, 4), number))
        self._saves.append(self._pool.submit(self._save, image, number))

    def _save(self, image: QImage, number: int) -> None:
        try:
            path = self.folder / f"{number:05d}.jpg"
            if not image.save(str(path), "JPG", 94):  # type: ignore[call-overload]
                raise OSError(f"Could not save {path}")
        finally:
            self._pending.release()

    def finish(self) -> None:
        self._pool.shutdown(wait=True)
        for save in self._saves:
            save.result()
        (self.folder / "timeline.json").write_text(json.dumps({
            "duration": self.clock,
            "window": config.WINDOW_SIZE,
            "frames": self._frames,
            **self.events,
        }), encoding="utf-8")
        print(f"Captured {self.clock:.1f} s, {len(self._frames)} distinct frames, "
              f"{self.dropped} dropped")
