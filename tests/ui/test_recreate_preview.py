"""Tests for the "Recreate Preview" action of the preview context menu."""

from __future__ import annotations

import threading
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from PIL import Image
from pytestqt.qtbot import QtBot

from donkeylens.data.image_index_repository import ImageIndexRepository
from donkeylens.ui.models.exif_list_model import ExifListModel
from donkeylens.ui.models.folder_list_model import FolderListModel
from donkeylens.ui.models.search_list_model import SearchListModel
from donkeylens.ui.view_models.app_controller import AppController
from donkeylens.ui.workers import preview_recreate_worker
from donkeylens.utils.preview_cache import preview_cache_path


@pytest.fixture
def sources(tmp_path: Path) -> list[Path]:
    """Two indexed transparent PNGs, each with a broken cached preview."""
    image_dir = tmp_path / "images"
    image_dir.mkdir()
    repo = ImageIndexRepository(tmp_path / "demo.db", key="")
    paths = []
    for name in ("a.png", "b.png"):
        path = image_dir / name
        Image.new("RGBA", (32, 32), (255, 0, 0, 0)).save(path)
        stat = path.stat()
        repo.upsert_image(
            str(path), name, stat.st_mtime, stat.st_size, {"FileName": name}, name
        )
        cached = preview_cache_path(str(path), tmp_path / "thumbs")
        cached.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), "red").save(cached, "JPEG")
        paths.append(path)
    repo.commit()
    repo.close()
    return paths


@pytest.fixture
def controller(
    qtbot: QtBot, tmp_path: Path, sources: list[Path]
) -> Generator[AppController, None, None]:
    cache_dir = tmp_path / "thumbs"
    result = AppController(
        tmp_path / "demo.db",
        SearchListModel(cache_dir=cache_dir),
        ExifListModel(),
        FolderListModel(),
        cache_dir=cache_dir,
    )
    with qtbot.waitSignal(result.totalResultsChanged, timeout=5000):
        result.unlock("")
    qtbot.waitUntil(lambda: result.totalResults == 2, timeout=5000)
    with qtbot.waitSignal(result.selectedImageSourceChanged, timeout=5000):
        result.selectResult(0)
    yield result
    result.close()


@pytest.fixture
def blocked_render(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[threading.Event, threading.Event], None, None]:
    """Hold rendering until released; yields ``(started, release)``."""
    started, release = threading.Event(), threading.Event()
    render: Callable[..., Image.Image] = preview_recreate_worker.render_preview

    def wait_then_render(*args: object, **kwargs: object) -> Image.Image:
        started.set()
        assert release.wait(10)
        return render(*args, **kwargs)

    monkeypatch.setattr(preview_recreate_worker, "render_preview", wait_then_render)
    yield started, release
    release.set()


def _cached(controller: AppController, tmp_path: Path) -> Path:
    return preview_cache_path(controller._pending_preview_path, tmp_path / "thumbs")


def _wait_until_idle(qtbot: QtBot, controller: AppController) -> None:
    qtbot.waitUntil(lambda: controller._preview_recreate_worker is None, timeout=10_000)


def test_recreate_preview_broken_preview_is_replaced_and_toggle_stays(
    qtbot: QtBot, controller: AppController, tmp_path: Path
) -> None:
    # Arrange
    old_source = controller.selectedImageSource

    # Act
    controller.recreatePreview()
    _wait_until_idle(qtbot, controller)

    # Assert
    with Image.open(_cached(controller, tmp_path)) as preview:
        assert preview.convert("RGBA").getpixel((16, 16))[3] == 0
    assert controller.selectedHasPreview is True
    assert controller.selectedImageSource.startswith("image://preview/")
    assert controller.selectedImageSource != old_source


def test_recreate_preview_without_stored_preview_creates_one(
    qtbot: QtBot, controller: AppController, tmp_path: Path
) -> None:
    # Arrange
    _cached(controller, tmp_path).unlink()
    controller.selectResult(0)
    assert controller.selectedHasPreview is False

    # Act
    controller.recreatePreview()
    _wait_until_idle(qtbot, controller)

    # Assert
    assert _cached(controller, tmp_path).exists()
    assert (controller.selectedHasPreview, controller.useRawPreview) == (True, False)


def test_recreate_preview_missing_source_keeps_old_preview(
    controller: AppController, tmp_path: Path
) -> None:
    # Arrange
    cached = _cached(controller, tmp_path)
    before = cached.read_bytes()
    Path(controller._pending_preview_path).unlink()

    # Act
    controller.recreatePreview()

    # Assert
    assert cached.read_bytes() == before
    assert (controller.selectedHasPreview, controller.statusIsError) == (True, True)


def test_recreate_preview_unreadable_source_keeps_old_preview(
    qtbot: QtBot, controller: AppController, tmp_path: Path
) -> None:
    # Arrange
    cached = _cached(controller, tmp_path)
    before = cached.read_bytes()
    Path(controller._pending_preview_path).write_bytes(b"not an image")

    # Act
    controller._pending_preview_pixel_count = 1
    controller.recreatePreview()
    _wait_until_idle(qtbot, controller)

    # Assert
    assert cached.read_bytes() == before
    assert controller.statusIsError is True


def test_recreate_preview_selection_changed_leaves_new_selection_alone(
    qtbot: QtBot,
    controller: AppController,
    blocked_render: tuple[threading.Event, threading.Event],
) -> None:
    # Arrange
    started, release = blocked_render
    controller.recreatePreview()
    assert started.wait(5)
    with qtbot.waitSignal(controller.selectedImageSourceChanged, timeout=5000):
        controller.selectResult(1)
    selected_source = controller.selectedImageSource

    # Act
    release.set()
    _wait_until_idle(qtbot, controller)

    # Assert
    assert controller.selectedImageSource == selected_source


def test_recreate_preview_discarded_while_rendering_writes_nothing(
    qtbot: QtBot,
    controller: AppController,
    blocked_render: tuple[threading.Event, threading.Event],
    tmp_path: Path,
) -> None:
    # Arrange
    started, release = blocked_render
    cached = _cached(controller, tmp_path)
    controller.recreatePreview()
    assert started.wait(5)

    # Act — what clearing previews or resetting the database does first
    controller._discard_preview_recreate()
    cached.unlink()
    release.set()
    _wait_until_idle(qtbot, controller)

    # Assert
    assert not cached.exists()


def test_close_during_recreate_preview_stops_worker(
    controller: AppController,
    blocked_render: tuple[threading.Event, threading.Event],
) -> None:
    # Arrange
    started, release = blocked_render
    controller.recreatePreview()
    worker = controller._preview_recreate_worker
    assert worker is not None and started.wait(5)
    threading.Timer(0.2, release.set).start()

    # Act
    controller.close()

    # Assert
    assert worker.isFinished()
