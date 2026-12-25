from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QUrl
from pytestqt.qtbot import QtBot

from donkeylens.data.ai_vec1_repository import AiVec1Repository
from donkeylens.data.ai_vector_backend import AiVectorBackend
from donkeylens.data.image_index_repository import ImageIndexRepository
from donkeylens.indexing.ai_indexer_service import AiIndexerService
from donkeylens.ui.models.exif_list_model import ExifListModel
from donkeylens.ui.models.folder_list_model import FolderListModel
from donkeylens.ui.models.search_list_model import SearchListModel
from donkeylens.ui.view_models.app_controller import AppController
from donkeylens.ui.workers.hybrid_search_worker import HybridSearchWorker


@pytest.fixture
def hybrid_controller(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[AppController, SearchListModel, list[str], list[str]]]:
    extension = os.environ.get("DONKEYLENS_VEC1_EXTENSION")
    if not extension:
        pytest.skip("DONKEYLENS_VEC1_EXTENSION is not configured")
    extension_path = Path(extension)
    db_path = tmp_path / "test.db"
    paths = [str(tmp_path / f"{index:03}.jpg") for index in range(125)]
    repo = ImageIndexRepository(db_path, key="")
    repo.upsert_images_batch([
        (path, Path(path).name, 1.0, 100, {},
         "Canon" if index < 70 else "Nikon", None, 1609459200.0)
        for index, path in enumerate(paths)
    ])
    repo.close()
    vectors = AiVec1Repository(db_path, "", extension_path)
    vectors.load()
    vector = np.ones(512, dtype=np.float32)
    vector /= np.linalg.norm(vector)
    vectors.add_images(np.stack([vector] * 60), paths[45:105])
    vectors.save()
    vectors.close()
    encoded: list[str] = []

    class FakeEncoder:
        def __init__(self, vector_repo: AiVectorBackend) -> None:
            pass

        def encode_text(self, text: str) -> np.ndarray:
            encoded.append(text)
            return vector

    monkeypatch.setattr("donkeylens.ui.workers.hybrid_search_worker.AiIndexerService", FakeEncoder)
    monkeypatch.setattr(
        "donkeylens.data.ai_search_session.bundled_vec1_extension", lambda: extension_path
    )
    model = SearchListModel(cache_dir=tmp_path / "thumbs")
    controller = AppController(db_path, model, ExifListModel(), FolderListModel())
    controller.unlock("")
    qtbot.waitUntil(
        lambda: not controller.isLocked and not controller.isSearching
        and controller.totalResults == 125 and controller._search_worker is None,
        timeout=10000,
    )
    yield controller, model, paths, encoded
    controller.close()


def test_hybrid_controller_pages_complete_union_without_requery(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, model, paths, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)

    assert controller.totalResults == 105, controller.searchError
    assert controller.loadedResults == 50
    assert controller.loadMore()
    qtbot.waitUntil(lambda: not controller._loading, timeout=10000)
    assert controller.loadedResults == 100, controller.searchError
    assert controller.loadMore()
    qtbot.waitUntil(lambda: controller.loadedResults == 105, timeout=10000)

    assert {model.get_path(index) for index in range(105)} == set(paths[:105])
    assert len({model.get_path(index) for index in range(105)}) == 105
    assert encoded == ["Canon"]


def test_hybrid_controller_sorts_cached_ranking_without_requery(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, model, _, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
    relevance_first = model.get_path(0)

    controller.setSortBy("filename_desc")
    qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)
    assert Path(model.get_path(0)).name == "104.jpg"
    controller.setSortBy("")
    qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)

    assert model.get_path(0) == relevance_first
    assert encoded == ["Canon"]
    assert controller.searchError == ""


def test_hybrid_controller_switch_cancels_inflight_ai_search(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, model, paths, _ = hybrid_controller
    encoding = Event()
    release = Event()

    class SlowTextEncoder:
        def __init__(self, vector_repo: AiVectorBackend) -> None:
            pass

        def encode_text(self, text: str) -> np.ndarray:
            encoding.set()
            assert release.wait(10)
            return np.full(512, 1 / np.sqrt(512), dtype=np.float32)

    monkeypatch.setattr("donkeylens.ui.workers.ai_search_worker.AiIndexerService", SlowTextEncoder)
    controller.setAiSearchMode(True)
    try:
        controller.aiSearch("deer")
        qtbot.waitUntil(encoding.is_set, timeout=10000)
        ai_worker = controller._ai_search_worker
        assert ai_worker is not None
        controller.setHybridSearchMode(True)
        controller.hybridSearch("Canon")
        controller.hybridSearch('Nikon ai:="deer"')
        with qtbot.assertNotEmitted(ai_worker.results_ready):
            with qtbot.waitSignal(ai_worker.finished, timeout=10000):
                release.set()
        qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)
    finally:
        release.set()

    assert controller.searchError == ""
    assert controller.totalResults == 35
    assert {model.get_path(row) for row in range(model.rowCount())} == set(paths[70:105])


def test_hybrid_controller_ignores_database_timestamp_change_during_search(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, _, _, encoded = hybrid_controller
    from donkeylens.ui.workers import hybrid_search_worker

    encoder_type = hybrid_search_worker.AiIndexerService
    original_encode = encoder_type.encode_text

    def encode_and_touch(encoder: object, text: str) -> np.ndarray:
        if not encoded:
            stat = controller._db_path.stat()
            os.utime(controller._db_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        return original_encode(encoder, text)

    monkeypatch.setattr(encoder_type, "encode_text", encode_and_touch)
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)

    assert encoded == ["Canon"]


def test_hybrid_controller_requeries_after_local_database_change(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, _, _, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
    assert controller._repo is not None
    controller._repo.upsert_image(
        str(controller._db_path.parent / "new.jpg"), "new.jpg", 1.0, 100, {}, "Canon"
    )

    assert not controller.loadMore()
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 106, timeout=10000)
    assert encoded == ["Canon", "Canon"]


def test_hybrid_controller_sort_requeries_after_database_change(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, model, _, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
    repo = ImageIndexRepository(controller._db_path, key="")
    repo.upsert_image(str(controller._db_path.parent / "new.jpg"), "new.jpg", 1.0, 100, {}, "Canon")
    repo.close()

    controller.setSortBy("filename_desc")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 106, timeout=10000)

    assert Path(model.get_path(0)).name == "new.jpg"
    assert encoded == ["Canon", "Canon"]


def test_hybrid_controller_restarts_stale_generation_after_database_change(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, _, _, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
    repo = ImageIndexRepository(controller._db_path, key="")
    new_path = str(controller._db_path.parent / "new.jpg")
    repo.upsert_image(new_path, "new.jpg", 1.0, 100, {}, "Canon")
    repo.close()

    assert not controller.loadMore()
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 106, timeout=10000)
    assert encoded == ["Canon", "Canon"]


def test_hybrid_controller_timer_refreshes_after_external_database_change(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, _, _, encoded = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
    repo = ImageIndexRepository(controller._db_path, key="")
    repo.upsert_image(str(controller._db_path.parent / "new.jpg"), "new.jpg", 1.0, 100, {}, "Canon")
    repo.close()

    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 106, timeout=10000)

    assert encoded == ["Canon", "Canon"]


def test_hybrid_controller_discards_failure_from_superseded_worker(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, _, _, _ = hybrid_controller
    started = Event()
    release = Event()
    original_run = HybridSearchWorker.run

    def run(worker: HybridSearchWorker) -> None:
        if worker._query == "old":
            started.set()
            if release.wait(10):
                worker.failed.emit("obsolete failure", worker._serial)
        else:
            original_run(worker)

    monkeypatch.setattr(HybridSearchWorker, "run", run)
    controller.setHybridSearchMode(True)
    try:
        controller.hybridSearch("old", "normal")
        qtbot.waitUntil(started.is_set, timeout=10000)
        controller.hybridSearch("Canon", "normal")
        qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)
        release.set()
        qtbot.waitUntil(lambda: not controller._finishing_search_workers, timeout=10000)
    finally:
        release.set()

    assert controller.totalResults == 105
    assert controller.searchError == ""


def test_hybrid_controller_stale_failure_does_not_clear_new_worker_busy_state(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, _, _, _ = hybrid_controller
    old_started = Event()
    new_started = Event()
    release_old = Event()
    release_new = Event()
    original_run = HybridSearchWorker.run

    def run(worker: HybridSearchWorker) -> None:
        if worker._query == "old":
            old_started.set()
            if release_old.wait(10):
                worker.failed.emit("obsolete failure", worker._serial)
        else:
            new_started.set()
            if release_new.wait(10):
                original_run(worker)

    monkeypatch.setattr(HybridSearchWorker, "run", run)
    controller.setHybridSearchMode(True)
    try:
        controller.hybridSearch("old", "normal")
        qtbot.waitUntil(old_started.is_set, timeout=10000)
        old_worker = controller._hybrid_search_worker
        assert old_worker is not None
        controller.hybridSearch("Canon", "normal")
        qtbot.waitUntil(new_started.is_set, timeout=10000)
        with qtbot.waitSignal(old_worker.finished, timeout=10000):
            release_old.set()
        assert controller.isSearching
        assert controller.searchError == ""
    finally:
        release_old.set()
        release_new.set()
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)


def test_hybrid_controller_retries_failure_from_changed_database_generation(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, _, _, encoded = hybrid_controller
    started = Event()
    release = Event()
    original_run = HybridSearchWorker.run
    attempts: list[int] = []

    def run(worker: HybridSearchWorker) -> None:
        attempts.append(worker._serial)
        if len(attempts) == 1:
            started.set()
            if release.wait(10):
                worker.failed.emit("stale failure", worker._serial)
        else:
            original_run(worker)

    monkeypatch.setattr(HybridSearchWorker, "run", run)
    controller.setHybridSearchMode(True)
    try:
        controller.hybridSearch("Canon", "normal")
        qtbot.waitUntil(started.is_set, timeout=10000)
        repo = ImageIndexRepository(controller._db_path, key="")
        repo.upsert_image(str(controller._db_path.parent / "new.jpg"), "new.jpg", 1.0, 100, {}, "Canon")
        repo.close()
        release.set()
        qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 106, timeout=10000)
    finally:
        release.set()

    assert len(attempts) == 2
    assert encoded == ["Canon"]
    assert controller.searchError == ""


def test_hybrid_controller_browse_restores_mode_and_query(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, _, _, _ = hybrid_controller
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)

    controller.enterBrowseTab("Canon")
    assert not controller.isHybridSearchMode
    query = controller.leaveBrowseTab()
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)

    assert query == "Canon"
    assert controller.isHybridSearchMode


def test_hybrid_controller_disabling_ai_restores_metadata_results(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, _, _, _ = hybrid_controller
    controller.setAiEnabled(True)
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 105, timeout=10000)

    controller.setAiEnabled(False)
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 70, timeout=10000)

    assert not controller.isHybridSearchMode


def test_hybrid_controller_saves_and_restores_image_set_search_view(
    qtbot: QtBot, hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]]
) -> None:
    controller, model, _, _ = hybrid_controller
    controller.setAiEnabled(True)
    controller.setHybridSearchMode(True)
    controller.hybridSearch('Canon ai:="deer"', "broad")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 25, timeout=10000)
    controller.setSortBy("filename_desc")
    qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)
    controller.setExtFilter("jpg")
    qtbot.waitUntil(lambda: not controller.isSearching, timeout=10000)
    set_id = controller.createImageSet("Saved view")

    assert controller.saveHybridSearchToImageSet(set_id)
    controller.setHybridSearchMode(False)
    controller.search("Nikon")
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 55, timeout=10000)
    assert controller.restoreHybridSearchFromImageSet(set_id)
    qtbot.waitUntil(lambda: not controller.isSearching and controller.totalResults == 25, timeout=10000)

    assert controller.hybridQuery == 'Canon ai:="deer"'
    assert controller.hybridPrecision == "broad"
    assert controller.hybridSortBy == "filename_desc"
    assert controller.extFilter == "jpg"
    assert Path(model.get_path(0)).name == "069.jpg"


@pytest.fixture
def photo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> QUrl:
    """A reference photo similar to the 60 images that have a vector."""
    vector = np.ones(512, dtype=np.float32) / np.sqrt(512, dtype=np.float32)
    monkeypatch.setattr(AiIndexerService, "encode_image", lambda _self, _image: vector)
    monkeypatch.setattr(AiIndexerService, "encode_text", lambda _self, _text: vector)
    path = tmp_path / "reference.png"
    Image.new("RGB", (8, 8), "red").save(path)
    return QUrl.fromLocalFile(str(path))


def _wait_idle(qtbot: QtBot, controller: AppController) -> None:
    qtbot.waitUntil(
        lambda: controller._hybrid_search_worker is None
        and controller._ai_search_worker is None and controller._search_worker is None,
        timeout=10000,
    )


def _start_hybrid(qtbot: QtBot, controller: AppController, query: str = "Canon") -> None:
    controller.setAiEnabled(True)
    controller.setHybridSearchMode(True)
    controller.hybridSearch(query, "normal")
    _wait_idle(qtbot, controller)


def test_hybrid_photo_combines_with_text_until_either_is_removed(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
) -> None:
    # Arrange
    controller, _model, _paths, _encoded = hybrid_controller
    _start_hybrid(qtbot, controller)
    totals = [controller.totalResults]

    # Act
    for action in (
        lambda: controller.searchByImageUrls([photo], "Canon"),
        lambda: controller.hybridSearch('Canon ai:="deer"', "normal"),
        lambda: controller.setSortBy("filename_desc"),
        lambda: controller.hybridSearch("", "normal"),
        lambda: controller.removeImageSearch("Canon"),
    ):
        action()
        _wait_idle(qtbot, controller)
        totals.append(controller.totalResults)

    # Assert
    assert totals == [105, 60, 25, 25, 60, 105]
    assert controller.imageSearchLabel == ""
    assert controller.hybridQuery == "Canon"


@pytest.mark.parametrize("failure", ["cancel", "unreadable"])
def test_hybrid_unfinished_photo_search_keeps_previous_results(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
    failure: str,
) -> None:
    # Arrange
    controller, _model, _paths, _encoded = hybrid_controller
    _start_hybrid(qtbot, controller)

    # Act
    if failure == "cancel":
        controller.searchByImageUrls([photo], "other text")
        assert controller.imageSearchPending
        controller.cancelImageSearch()
    else:
        Path(photo.toLocalFile()).write_bytes(b"not an image")
        controller.searchByImageUrls([photo], "other text")
    _wait_idle(qtbot, controller)

    # Assert
    assert controller.totalResults == 105
    assert controller.hybridQuery == "Canon"
    assert controller.imageSearchLabel == ""
    assert bool(controller.imageSearchMessage) == (failure == "unreadable")
    assert controller.loadMore()


def test_hybrid_photo_refresh_failure_is_not_retried_for_same_index(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    controller, _model, paths, _encoded = hybrid_controller
    _start_hybrid(qtbot, controller)
    controller.searchByImageUrls([photo], "Canon")
    _wait_idle(qtbot, controller)

    def fail(_self: AiIndexerService, _text: str) -> np.ndarray:
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(HybridSearchWorker, "_search_index", fail)
    assert controller._repo is not None
    controller._repo.upsert_image(paths[0], "000.jpg", 2.0, 100, {}, "Canon")
    controller._repo.commit()

    # Act
    controller._check_hybrid_generation()
    _wait_idle(qtbot, controller)
    controller._check_hybrid_generation()

    # Assert
    assert controller._hybrid_search_worker is None
    assert controller.imageSearchMessage != ""
    assert controller.totalResults == 60
    assert controller.imageSearchLabel == "reference.png"


def test_hybrid_canceled_first_photo_search_runs_interrupted_text_search(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
) -> None:
    # Arrange
    controller, _model, _paths, _encoded = hybrid_controller
    controller.setAiEnabled(True)
    controller.setHybridSearchMode(True)
    controller.hybridSearch("Canon", "normal")

    # Act
    controller.searchByImageUrls([photo], "Canon")
    controller.cancelImageSearch()
    _wait_idle(qtbot, controller)

    # Assert
    assert controller.totalResults == 105
    assert controller.imageSearchLabel == ""


def test_photo_survives_switch_between_ai_and_hybrid_but_not_exif(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
) -> None:
    # Arrange
    controller, _model, _paths, _encoded = hybrid_controller
    controller.setAiEnabled(True)
    controller.setAiSearchMode(True)
    controller.searchByImageUrls([photo], "deer")

    # Act: the first switch happens while the photo is still being searched.
    controller.setHybridSearchMode(True)
    controller.hybridSearch('Canon ai:="deer"', "normal")
    _wait_idle(qtbot, controller)
    hybrid = controller.imageSearchLabel, controller.totalResults
    controller.setAiSearchMode(True)
    controller.aiSearch("deer", "normal")
    _wait_idle(qtbot, controller)
    ai = controller.imageSearchLabel, controller.totalResults
    controller.setAiSearchMode(False)

    # Assert
    assert hybrid == ("reference.png", 25)
    assert ai == ("reference.png", 60)
    assert not controller.isHybridSearchMode
    assert controller.imageSearchLabel == ""


@pytest.mark.parametrize("mode", ["ai", "hybrid"])
@pytest.mark.parametrize("pending", [False, True])
def test_photo_search_browse_and_back_restores_reference(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
    mode: str,
    pending: bool,
) -> None:
    # Arrange
    controller, model, paths, _encoded = hybrid_controller
    controller.setAiEnabled(True)
    if mode == "ai":
        controller.setAiSearchMode(True)
    else:
        controller.setHybridSearchMode(True)
    controller.searchByImageUrls([photo], "deer")
    if not pending:
        _wait_idle(qtbot, controller)
        assert controller.selectResultById(model.get_image_id(40) or 0) >= 0
        selected = model.get_path(40)

    # Act
    controller.enterBrowseTab("deer")
    assert controller.imageSearchLabel == ""
    controller.browseFolder(str(Path(paths[0]).parent))
    _wait_idle(qtbot, controller)
    controller.leaveBrowseTab()
    _wait_idle(qtbot, controller)

    # Assert
    assert controller.imageSearchLabel == "reference.png"
    assert controller.totalResults == 60
    if not pending:
        assert model.get_path(controller.currentResultRow) == selected


def test_hybrid_save_view_with_photo_is_refused(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
) -> None:
    # Arrange
    controller, _model, _paths, _encoded = hybrid_controller
    _start_hybrid(qtbot, controller)
    set_id = controller.createImageSet("Deer")
    controller.searchByImageUrls([photo], "Canon")
    _wait_idle(qtbot, controller)

    # Act
    with_photo = controller.saveHybridSearchToImageSet(set_id)
    message = controller.imageSetStatus
    controller.removeImageSearch()
    _wait_idle(qtbot, controller)

    # Assert
    assert not with_photo
    assert "image" in message
    assert controller.saveHybridSearchToImageSet(set_id)


def test_find_similar_from_hybrid_starts_fresh_while_use_preview_combines(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
) -> None:
    # Arrange
    controller, model, paths, _encoded = hybrid_controller
    for path in paths[45:70]:
        Image.new("RGB", (8, 8), "red").save(path)
    _start_hybrid(qtbot, controller, 'Canon ai:="deer"')
    controller.selectResult(0)

    # Act
    assert controller.addPreviewToSearch('Canon ai:="deer"')
    _wait_idle(qtbot, controller)
    combined = controller.isHybridSearchMode, controller.totalResults
    assert controller.searchByPreview("normal", model.get_image_id(0) or 0)
    _wait_idle(qtbot, controller)

    # Assert: the reference itself is not part of its own results.
    assert combined == (True, 24)
    assert controller.isAiSearchMode and not controller.isHybridSearchMode
    assert controller.totalResults == 59


@pytest.mark.parametrize("mode", ["ai", "hybrid"])
def test_photo_precision_change_reruns_search_without_changing_text_precision(
    qtbot: QtBot,
    hybrid_controller: tuple[AppController, SearchListModel, list[str], list[str]],
    photo: QUrl,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    # Arrange: the reference is 0.78 similar to every indexed photo, which only Broad accepts.
    controller, _model, _paths, _encoded = hybrid_controller
    vector = np.ones(512, dtype=np.float32) / np.sqrt(512, dtype=np.float32)
    other = np.concatenate([vector[:256], -vector[256:]])
    reference = 0.78 * vector + np.sqrt(1 - 0.78**2, dtype=np.float32) * other
    monkeypatch.setattr(AiIndexerService, "encode_image", lambda _self, _image: reference)
    controller.setAiEnabled(True)
    if mode == "ai":
        controller.setAiSearchMode(True)
    else:
        controller.setHybridSearchMode(True)
    controller.searchByImageUrls([photo], "deer")
    _wait_idle(qtbot, controller)
    normal = controller.totalResults

    # Act
    controller.setImageSearchPrecision("broad")
    _wait_idle(qtbot, controller)

    # Assert
    assert (normal, controller.totalResults) == (0, 60)
    assert controller.imageSearchPrecision == "broad"
    assert controller.hybridPrecision == "normal"
