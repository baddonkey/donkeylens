"""Match indexed photos against one reference image, shared by AI and Hybrid search."""
from __future__ import annotations

import base64
import logging
import stat
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from ...config import thumb_cache_dir
from ...data.ai_vector_backend import (
    AiVectorBackend,
    AiVectorIndexChangedError,
    AiVectorIndexError,
    AiVectorIndexMissingError,
)
from ...data.image_index_repository import ImageIndexRepository
from ...i18n import _
from ...indexing.ai_indexer_service import RENDERED_SOURCE_EDGE, AiIndexerService
from ...indexing.image_utils import needs_rendered_decode
from ...models.image_search_query import (
    EncodedImageSearch,
    ImageSearchFile,
    ImageSearchQuery,
)
from ...utils.preview_cache import CachedPreviewReader
from ...utils.preview_render import flatten_to_rgb, render_preview

_log = logging.getLogger(__name__)

_CROP_VIEWS = ("top_left", "top_right", "bottom_left", "bottom_right")
_THRESHOLDS = {"fine": 0.88, "normal": 0.82, "broad": 0.75}


class ImageSearchInputError(ValueError):
    """The submitted reference does not contain a readable still image."""


class ImageSearchOriginalUnavailableError(ImageSearchInputError):
    """The reference's original file is missing, e.g. its drive is not connected."""


class ImageSearchModelError(RuntimeError):
    """The local image encoder is unavailable."""


class ImageReferenceSearch:
    """Resolve one image reference and rank indexed photos by similarity to it."""

    def __init__(
        self,
        db_path: Path,
        key: str,
        query: ImageSearchQuery,
        *,
        precision: str,
        partial_matches: bool,
        encoded: EncodedImageSearch | None,
        canceled: Callable[[], bool],
    ) -> None:
        self.query = query
        self.encoded = encoded
        self.error_action = ""
        self._db_path = db_path
        self._key = key
        self._threshold = _THRESHOLDS.get(precision, _THRESHOLDS["normal"])
        self._partial_matches = partial_matches
        self._canceled = canceled
        self._source_row: tuple[str, int, float] | None = None
        self._decoded: tuple[Image.Image, tuple[int, float] | None] | None = None

    def prepare(self, image_repo: ImageIndexRepository) -> None:
        """Find the indexed source, or decode the reference, before opening the AI index."""
        self._source_row = self._find_source_row(image_repo)
        # Indexed references resolve from the stored vector or cached previews
        # inside the lease; only others are decoded up front.
        if self.encoded is None and self._source_row is None:
            self._decoded = self._decode_reference(self.query)

    def encode(self, vector_repo: AiVectorBackend) -> bool:
        """Encode the reference; return False when the search was canceled."""
        if not vector_repo.get_vector_count():
            raise AiVectorIndexMissingError
        self.encoded = self._encode_reference(
            self.query, self._decoded, self._source_row, vector_repo
        )
        self._decoded = None
        return self.encoded is not None

    def close(self) -> None:
        self._key = ""

    def _find_source_row(self, image_repo: ImageIndexRepository) -> tuple[str, int, float] | None:
        query = self.query
        if not isinstance(query, ImageSearchFile):
            return None
        return image_repo.get_image_search_source(query.path, image_id=query.image_id)

    def error_message(self, error: Exception) -> str:
        if isinstance(error, ImageSearchInputError):
            cause = error.__cause__ or error
            _log.warning("Image search reference unusable (%s): %s", type(cause).__name__, cause)
        if isinstance(error, ImageSearchOriginalUnavailableError):
            return _("The original file isn't available. Connect its drive and try again.")
        if isinstance(error, ImageSearchInputError):
            return _("Choose one readable image file.")
        if isinstance(error, AiVectorIndexMissingError):
            self.error_action = "folders"
            return _("Run AI-Scan in Indexed Folders to search by image.")
        if isinstance(error, AiVectorIndexChangedError):
            return _("The AI index changed during the search. Try the search again.")
        if isinstance(error, AiVectorIndexError):
            self.error_action = "folders"
            return _("The AI index is incompatible with the active model. Run AI Full Scan for the affected folders.")
        if isinstance(error, (ImageSearchModelError, ImportError, FileNotFoundError)):
            self.error_action = "settings"
            return _("The AI model is unavailable. Check AI search setup in Settings, then run AI-Scan.")
        _log.error("Image search failed (%s)", type(error).__name__)
        return _("Search by image failed. Try the search again.")

    @staticmethod
    def _decode_reference(
        query: ImageSearchQuery,
    ) -> tuple[Image.Image, tuple[int, float] | None]:
        try:
            if isinstance(query, ImageSearchFile):
                before = query.path.stat()
                if not stat.S_ISREG(before.st_mode):
                    raise ImageSearchInputError("not a regular file")
                if needs_rendered_decode(query.path):
                    # Pillow cannot read RAW/video; render like the preview cache does.
                    image = flatten_to_rgb(
                        render_preview(str(query.path), RENDERED_SOURCE_EDGE)
                    )
                else:
                    with Image.open(query.path) as original:
                        # MPO is a still JPEG with extra embedded frames (e.g. iPhone
                        # depth/gain maps); its first frame is the photo itself.
                        if getattr(original, "is_animated", False) and original.format != "MPO":
                            raise ImageSearchInputError("animated image")
                        image = AiIndexerService.oriented_rgb(original)
                after = query.path.stat()
                if (after.st_mtime_ns, after.st_size) != (before.st_mtime_ns, before.st_size):
                    raise ImageSearchInputError("file changed while reading")
                return image, (after.st_size, after.st_mtime)
            return flatten_to_rgb(Image.frombytes("RGBA", query.size, query.rgba)), None
        except ImageSearchInputError:
            raise
        except FileNotFoundError as exc:
            raise ImageSearchOriginalUnavailableError from exc
        except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
            raise ImageSearchInputError from exc

    @staticmethod
    def _index_still_valid(query: ImageSearchQuery, source_row: tuple[str, int, float]) -> bool:
        """Return whether indexed data may stand in for the original, without reading it.

        True when the original still matches its stored stamp, or when it is
        unreachable (e.g. an unmounted drive) so the index is the best copy.
        """
        if not isinstance(query, ImageSearchFile):
            return False
        try:
            current = query.path.stat()
        except OSError:
            return True
        return stat.S_ISREG(current.st_mode) and (current.st_size, current.st_mtime) == source_row[1:]

    def _cached_reference(
        self, source_row: tuple[str, int, float], *, thumbnail_suffices: bool,
    ) -> Image.Image | None:
        """Load the cached thumbnail or preview AI-Scan would use, if present."""
        path, size, mtime = source_row
        reader = CachedPreviewReader(thumb_cache_dir(self._db_path), self._key)
        image = reader.load_thumb(path, mtime, size) if thumbnail_suffices else None
        if image is None:
            image = reader.load(path, mtime, size)
        return flatten_to_rgb(image) if image is not None else None

    def _encode_reference(
        self,
        query: ImageSearchQuery,
        decoded: tuple[Image.Image, tuple[int, float] | None] | None,
        source_row: tuple[str, int, float] | None,
        vector_repo: AiVectorBackend,
    ) -> EncodedImageSearch | None:
        cached = self.encoded
        if (
            cached is not None
            and cached.profile_id == vector_repo.profile.identifier
            and (cached.crop_vectors or not self._partial_matches)
        ):
            return cached
        image: Image.Image | None = None
        stored: dict[str, np.ndarray] = {}
        if decoded is None and source_row is not None and self._index_still_valid(query, source_row):
            stored = vector_repo.get_view_vectors(source_row[0])
            image = self._cached_reference(source_row, thumbnail_suffices="full" in stored)
        if image is None:
            image, stamp = decoded if decoded is not None else self._decode_reference(query)
            if not stored and source_row is not None and stamp == source_row[1:]:
                stored = vector_repo.get_view_vectors(source_row[0])
        if self._canceled():
            return None
        vector = stored.get("full")
        crop_vectors: tuple[np.ndarray, ...] = ()
        if self._partial_matches:
            crop_vectors = tuple(stored[view] for view in _CROP_VIEWS if view in stored)
        try:
            encoder = AiIndexerService(vector_repo, profile=vector_repo.profile)
            if vector is None:
                vector = encoder.encode_image(image)
            if self._partial_matches and len(crop_vectors) != len(_CROP_VIEWS):
                crops = AiIndexerService.build_image_views(image)[1:]
                crop_vectors = tuple(encoder.encode_image(crop) for _view, crop in crops)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise ImageSearchModelError from exc
        for candidate in (vector, *crop_vectors):
            if not np.isfinite(candidate).all() or not np.any(candidate):
                raise ImageSearchModelError("The model returned an invalid image embedding")
        if self._canceled():
            return None
        buf = BytesIO()
        image.thumbnail((64, 64))
        image.convert("RGB").save(buf, format="PNG")
        thumbnail = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        return EncodedImageSearch(vector_repo.profile.identifier, vector, thumbnail, crop_vectors)

    def matches(
        self, vector_repo: AiVectorBackend, allowed_paths: set[str],
    ) -> list[tuple[str, float]]:
        """Rank the allowed photos similar to the reference, excluding its indexed source."""
        if self.encoded is None:
            raise RuntimeError("Image reference is not encoded")
        if self._source_row is not None:
            allowed_paths = allowed_paths - {self._source_row[0]}
        hits = vector_repo.search_filtered(
            self.encoded.vector, allowed_paths, top_k=None,
            threshold=self._threshold, stable_image_order=True,
        )
        if self._partial_matches:
            hits = self._add_partial_matches(vector_repo, hits, allowed_paths)
        return hits

    def _add_partial_matches(
        self,
        vector_repo: AiVectorBackend,
        hits: list[tuple[str, float]],
        allowed_paths: set[str],
    ) -> list[tuple[str, float]]:
        """Add photos that match one of the reference's crops, keeping each photo's best score."""
        assert self.encoded is not None
        best = dict(hits)
        order = {path: index for index, (path, _score) in enumerate(hits)}
        for crop in self.encoded.crop_vectors:
            # Crops are compared with full views only; crop-vs-crop mostly matches backgrounds.
            for path, score in vector_repo.search_filtered(
                crop, allowed_paths, top_k=None, threshold=self._threshold, view_key="full",
            ):
                if score > best.get(path, -1.0):
                    best[path] = score
                order.setdefault(path, len(order))
        return sorted(best.items(), key=lambda hit: (-hit[1], order[hit[0]]))
