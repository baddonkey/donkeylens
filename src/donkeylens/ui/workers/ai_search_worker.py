from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import QThread, Signal

from ...data.ai_search_session import AiSearchSession
from ...data.ai_vector_backend import AiVectorBackend
from ...data.hybrid_search import reciprocal_rank_scores
from ...data.image_index_repository import ImageIndexRepository
from ...i18n import _
from ...indexing.ai_indexer_service import AiIndexerService
from ...models.image_search_query import EncodedImageSearch, ImageSearchQuery
from .image_reference_search import ImageReferenceSearch, ImageSearchModelError


class AiSearchWorker(QThread):
    """Run a CLIP vector search off the GUI thread.

    Encodes *query_text* with the CLIP text encoder, queries the active AI index,
    then hydrates the resulting paths into full image rows from the SQLite DB
    and emits them through the same ``results_ready`` signal shape as
    :class:`~donkeylens.ui.workers.search_worker.SearchWorker` so the
    controller can reuse ``_on_search_finished`` verbatim.

    *query_text* may be an image reference instead. *text* then adds a text
    condition: only photos matching both are returned, ranked by both.
    *image_precision* defaults to *precision*.

    Signals
    -------
    results_ready(rows, total, format_counts, serial)
        *rows* is a list of ``(id, path, filename, metadata_json, size, mtime)``
        tuples ordered by cosine similarity (highest first).
        *total* equals ``len(rows)``.
        *format_counts* is always ``[]`` (no file-type facets in AI mode).
        *serial* matches the constructor argument.
    failed(str)
        Emitted if the search raises an exception.
    """

    results_ready: Signal = Signal(list, int, list, int)
    failed: Signal = Signal(str)

    _PRECISION_THRESHOLD: ClassVar[dict[str, float]] = {
        "fine":   0.22,
        "normal": 0.20,
        # Low enough for single words that describe only part of a picture.
        "broad":  0.12,
    }
    _MAX_RESULTS = 2000

    def __init__(
        self,
        db_path: Path,
        key: str,
        query_text: str | ImageSearchQuery,
        serial: int,
        *,
        precision: str = "normal",
        path_filter: list[str] | None = None,
        ext_filter: str = "",
        date_from: int | None = None,
        date_to: int | None = None,
        image_set_id: int | None = None,
        session: AiSearchSession | None = None,
        encoded_image: EncodedImageSearch | None = None,
        marked_only: bool = False,
        partial_matches: bool = False,
        text: str = "",
        image_precision: str | None = None,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._key = key
        self.image_query = query_text if not isinstance(query_text, str) else None
        self._query_text = query_text if isinstance(query_text, str) else text
        self._reference = ImageReferenceSearch(
            db_path, key, self.image_query,
            precision=image_precision or precision, partial_matches=partial_matches,
            encoded=encoded_image, canceled=self.isInterruptionRequested,
        ) if self.image_query is not None else None
        # Reference thumbnail shown while the search runs (set by the controller).
        self.pending_thumbnail = ""
        self._serial = serial
        self._threshold = self._PRECISION_THRESHOLD.get(
            precision, self._PRECISION_THRESHOLD["normal"]
        )
        self._marked_only = marked_only
        self._path_filter = path_filter
        self._ext_filter = ext_filter
        self._date_from = date_from
        self._date_to = date_to
        self._image_set_id = image_set_id
        self._session = session or AiSearchSession(db_path)
        self._owns_session = session is None
        # Semantic result paths BEFORE the date filter is applied.  The
        # controller reads this to build the year-histogram so selecting a
        # single year does not collapse the other selectable years.
        self.facet_paths: list[str] = []
        # macOS limits secondary thread stacks to 512 kB by default, which is
        # too small for the lazy torch + open_clip imports.  64 MB gives ample
        # headroom without measurable overhead.
        self.setStackSize(64 * 1024 * 1024)

    @property
    def text(self) -> str:
        return self._query_text

    @property
    def encoded_image(self) -> EncodedImageSearch | None:
        return self._reference.encoded if self._reference is not None else None

    @property
    def image_error_action(self) -> str:
        return self._reference.error_action if self._reference is not None else ""

    def run(self) -> None:
        image_repo: ImageIndexRepository | None = None
        reference = self._reference
        try:
            if self.isInterruptionRequested():
                return
            image_repo = ImageIndexRepository(
                self._db_path, key=self._key, read_only=reference is not None,
            )
            if reference is not None:
                image_repo.conn.execute("BEGIN")
                reference.prepare(image_repo)
                with self._session.repository(self._key, read_only=True) as vector_repo:
                    if self.isInterruptionRequested():
                        return
                    rows = self._search(vector_repo, image_repo)
            else:
                with self._session.repository(self._key) as vector_repo:
                    if self.isInterruptionRequested():
                        return
                    rows = self._search(vector_repo, image_repo)
            if not self.isInterruptionRequested():
                self.results_ready.emit(rows, len(rows), [], self._serial)
        except Exception as exc:  # noqa: BLE001
            if not self.isInterruptionRequested():
                self.failed.emit(
                    str(exc) if reference is None else reference.error_message(exc)
                )
        finally:
            if image_repo is not None:
                image_repo.close()
            if self._owns_session:
                self._session.close()
            if reference is not None:
                reference.close()
            self._key = ""

    def _search_reference(
        self, vector_repo: AiVectorBackend, reference: ImageReferenceSearch, allowed_paths: set[str],
    ) -> list[str]:
        """Rank photos similar to the reference that also match the text, if any."""
        photo_paths = [path for path, _score in reference.matches(vector_repo, allowed_paths)]
        if not self._query_text.strip() or not photo_paths or self.isInterruptionRequested():
            return photo_paths
        try:
            text_vector = AiIndexerService(vector_repo).encode_text(self._query_text.strip())
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise ImageSearchModelError from exc
        text_paths = [path for path, _score in vector_repo.search_filtered(
            text_vector, set(photo_paths), top_k=None,
            threshold=self._threshold, stable_image_order=True,
        )]
        matching = set(text_paths)
        photo_paths = [path for path in photo_paths if path in matching]
        scores = reciprocal_rank_scores(photo_paths, text_paths)
        # A stable sort breaks ties in favor of the closer photo match.
        return sorted(photo_paths, key=lambda path: -scores[path])

    def _search(
        self,
        vector_repo: AiVectorBackend,
        image_repo: ImageIndexRepository,
    ) -> list[tuple[int, str, str, str, int, float]]:
        reference = self._reference
        if reference is not None and not reference.encode(vector_repo):
            return []
        # Facet scope excludes dates so selecting a year keeps the timeline.
        facet_allowed_paths = image_repo.get_filtered_paths(
            path_filter=self._path_filter,
            ext_filter=self._ext_filter,
            restrict_to_enabled_folders=True,
            image_set_id=self._image_set_id,
            marked_only=self._marked_only,
        )
        if not facet_allowed_paths:
            self.facet_paths = []
            return []

        display_allowed_paths = facet_allowed_paths
        if self._date_from is not None or self._date_to is not None:
            display_allowed_paths = image_repo.get_filtered_paths(
                path_filter=self._path_filter,
                ext_filter=self._ext_filter,
                restrict_to_enabled_folders=True,
                date_from=self._date_from,
                date_to=self._date_to,
                image_set_id=self._image_set_id,
                marked_only=self._marked_only,
            )

        query_text = self._query_text.strip()
        if reference is not None or query_text:
            if reference is not None:
                ranked_facet_paths = self._search_reference(
                    vector_repo, reference, facet_allowed_paths
                )
                if self.isInterruptionRequested():
                    return []
            else:
                if not vector_repo.get_vector_count():
                    raise RuntimeError(_(
                        "AI index is empty. Run AI Full Scan for every indexed folder."
                    ))
                query_vec = AiIndexerService(vector_repo).encode_text(query_text)
                if self.isInterruptionRequested():
                    return []
                hits = vector_repo.search_filtered(
                    query_vec, facet_allowed_paths, top_k=None, threshold=self._threshold,
                )
                ranked_facet_paths = [path for path, _score in hits]
            ranked_paths = [
                path for path in ranked_facet_paths if path in display_allowed_paths
            ][:self._MAX_RESULTS]
        else:
            ranked_facet_paths = sorted(facet_allowed_paths)
            ranked_paths = [path for path in ranked_facet_paths if path in display_allowed_paths]

        self.facet_paths = list(ranked_facet_paths)

        rows = image_repo.get_images_by_paths(
            ranked_paths,
            path_filter=self._path_filter,
            ext_filter=self._ext_filter,
            restrict_to_enabled_folders=True,
            date_from=self._date_from,
            date_to=self._date_to,
            image_set_id=self._image_set_id,
        )
        return rows
