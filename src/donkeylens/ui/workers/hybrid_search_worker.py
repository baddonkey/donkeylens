from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from PySide6.QtCore import QThread, Signal

from ...data.ai_search_session import AiSearchSession
from ...data.hybrid_search import (
    HybridSearchCanceled,
    HybridSearchResults,
    build_hybrid_results,
)
from ...data.image_index_repository import ImageIndexRepository
from ...i18n import _
from ...indexing.ai_indexer_service import AiIndexerService
from ...models.image_search_query import EncodedImageSearch, ImageSearchQuery
from ...search_query import SearchQueryParseError, parse_hybrid_search_query
from .ai_search_worker import AiSearchWorker
from .image_reference_search import ImageReferenceSearch, ImageSearchModelError


class _HybridScope(TypedDict):
    sort_by: str
    path_filter: list[str] | None
    ext_filter: str
    restrict_to_enabled_folders: bool
    marked_only: bool
    date_from: int | None
    date_to: int | None
    image_set_id: int | None


class HybridSearchWorker(QThread):
    """Build a Hybrid generation off the UI thread and hydrate its first page."""

    results_ready: Signal = Signal(list, int, int)
    failed: Signal = Signal(str, int)
    canceled: Signal = Signal(int)

    def __init__(
        self,
        db_path: Path,
        key: str,
        query: str,
        serial: int,
        *,
        page_size: int = 50,
        precision: str = "normal",
        sort_by: str = "",
        path_filter: list[str] | None = None,
        ext_filter: str = "",
        restrict_to_enabled_folders: bool = True,
        marked_only: bool = False,
        date_from: int | None = None,
        date_to: int | None = None,
        image_set_id: int | None = None,
        session: AiSearchSession | None = None,
        cached_results: HybridSearchResults | None = None,
        image_query: ImageSearchQuery | None = None,
        encoded_image: EncodedImageSearch | None = None,
        partial_matches: bool = False,
        image_precision: str | None = None,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._key = key
        self._query = query
        self._serial = serial
        self._page_size = page_size
        if precision not in AiSearchWorker._PRECISION_THRESHOLD:
            raise ValueError(f"Unknown AI search precision: {precision}")
        self._threshold = AiSearchWorker._PRECISION_THRESHOLD[precision]
        self._options: _HybridScope = {
            "sort_by": sort_by,
            "path_filter": path_filter,
            "ext_filter": ext_filter,
            "restrict_to_enabled_folders": restrict_to_enabled_folders,
            "marked_only": marked_only,
            "date_from": date_from,
            "date_to": date_to,
            "image_set_id": image_set_id,
        }
        self._session = session or AiSearchSession(db_path)
        self._owns_session = session is None
        self._cached_results = cached_results
        self.image_query = image_query
        # Reference thumbnail shown while the search runs (set by the controller).
        self.pending_thumbnail = ""
        # Database and AI index state the search started from (set by the controller).
        self.generation: tuple[int, int, tuple[int, int] | None] | None = None
        self._reference = ImageReferenceSearch(
            db_path, key, image_query,
            precision=image_precision or precision, partial_matches=partial_matches,
            encoded=encoded_image, canceled=self.isInterruptionRequested,
        ) if image_query is not None else None
        self.results: HybridSearchResults | None = None
        self.year_counts: list[tuple[int, int]] = []
        self.format_counts: list[tuple[str, int]] = []
        self.setStackSize(64 * 1024 * 1024)

    @property
    def text(self) -> str:
        return self._query

    @property
    def encoded_image(self) -> EncodedImageSearch | None:
        return self._reference.encoded if self._reference is not None else None

    @property
    def image_error_action(self) -> str:
        return self._reference.error_action if self._reference is not None else ""

    def _check_canceled(self) -> None:
        if self.isInterruptionRequested():
            raise HybridSearchCanceled("Hybrid search was canceled.")

    def _search_index(
        self, repo: ImageIndexRepository, semantic_text: str
    ) -> HybridSearchResults:
        """Search with the AI index, for a text query, a reference photo, or both."""
        reference = self._reference
        if reference is not None:
            reference.prepare(repo)
        with self._session.repository(self._key, read_only=reference is not None) as vectors:
            if reference is None and not vectors.get_vector_count():
                raise RuntimeError(_(
                    "AI index is empty. Run AI Full Scan for every indexed folder."
                ))
            self._check_canceled()
            if reference is not None and not reference.encode(vectors):
                raise HybridSearchCanceled("Hybrid search was canceled.")
            query_vector = None
            if semantic_text:
                try:
                    query_vector = AiIndexerService(vectors).encode_text(semantic_text)
                except (ImportError, OSError, RuntimeError, ValueError) as exc:
                    if reference is None:
                        raise
                    raise ImageSearchModelError from exc
            return build_hybrid_results(
                repo, vectors, self._query, query_vector,
                threshold=self._threshold,
                canceled=self.isInterruptionRequested,
                photo_matches=(
                    (lambda paths: reference.matches(vectors, paths))
                    if reference is not None else None
                ),
                **self._options,
            )

    def run(self) -> None:
        try:
            parsed = parse_hybrid_search_query(self._query)
            repo = ImageIndexRepository(
                self._db_path, key=self._key, read_only=self._reference is not None,
            )
            try:
                repo.conn.execute("BEGIN")
                self._check_canceled()
                if self._cached_results is not None:
                    self.results = self._sort_cached(
                        repo, parsed.metadata_query,
                        bool(parsed.semantic_text) or self._reference is not None,
                    )
                elif parsed.semantic_text or self._reference is not None:
                    self.results = self._search_index(repo, parsed.semantic_text)
                else:
                    self.results = build_hybrid_results(
                        repo, None, self._query, None,
                        canceled=self.isInterruptionRequested,
                        **self._options,
                    )
                self._check_canceled()
                rows = self.results.hydrate_page(repo, 0, self._page_size)
                self.year_counts = repo.get_year_counts_by_paths(list(self.results.facet_paths))
                self.format_counts = repo.get_format_counts_by_paths(
                    list(self.results.format_paths)
                )
                self._check_canceled()
                self.results_ready.emit(rows, len(self.results.matches), self._serial)
            finally:
                repo.close()
        except HybridSearchCanceled:
            self.results = None
            self.canceled.emit(self._serial)
        except Exception as exc:  # noqa: BLE001
            self.results = None
            message = (
                str(exc)
                if self._reference is None or isinstance(exc, SearchQueryParseError)
                else self._reference.error_message(exc)
            )
            self.failed.emit(message, self._serial)
        finally:
            if self._owns_session:
                self._session.close()
            if self._reference is not None:
                self._reference.close()
            self._key = ""

    def _sort_cached(
        self, repo: ImageIndexRepository, metadata_query: str, is_ranked: bool
    ) -> HybridSearchResults:
        results = self._cached_results
        if results is None:
            raise RuntimeError("Hybrid results are unavailable for sorting.")
        if not self._options["sort_by"] and is_ranked:
            matches = sorted(results.matches, key=lambda match: (-match.relevance, match.image_id))
        else:
            matches_by_id = {match.image_id: match for match in results.matches}
            matches = []
            options = {**self._options, "sort_by": self._options["sort_by"] or "filename_asc"}
            for position, (image_id, _) in enumerate(
                repo.iter_hybrid_candidates(metadata_query, scope_only=True, **options)
            ):
                if position % 1024 == 0 and self.isInterruptionRequested():
                    raise HybridSearchCanceled("Hybrid search was canceled.")
                match = matches_by_id.get(image_id)
                if match is not None:
                    matches.append(match)
            if len(matches) != len(results.matches):
                raise RuntimeError("Hybrid results changed; repeat the search.")
        return HybridSearchResults(
            tuple(matches), results.facet_paths, results.format_paths, results.total_count
        )
