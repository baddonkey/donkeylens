"""Run the real application and operate it like a careful presenter."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt
from PySide6.QtCore import QTimer, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QImageReader, QKeyEvent, QKeySequence, QMouseEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWebEngineQuick import QtWebEngineQuick

from shiboken6 import Shiboken

from donkeylens import i18n
from donkeylens.i18n import translator as translator_module
from donkeylens.ui.gettext_translator import GettextTranslator
from donkeylens.ui.models.checked_filter_proxy_model import CheckedFilterProxyModel
from donkeylens.ui.models.exif_list_model import ExifListModel
from donkeylens.ui.models.folder_list_model import FolderListModel
from donkeylens.ui.models.search_list_model import SearchListModel
from donkeylens.ui.models.settings_model import SettingsModel
from donkeylens.ui.providers.preview_image_provider import PreviewImageProvider
from donkeylens.ui.providers.raw_image_provider import RawImageProvider
from donkeylens.ui.providers.recycle_bin_image_provider import RecycleBinImageProvider
from donkeylens.ui.providers.thumb_image_provider import ThumbnailImageProvider
from donkeylens.ui.view_models.app_controller import AppController
from donkeylens.config import settings_path, thumb_cache_dir
from product_reel import config
from product_reel.capture import Recorder
from product_reel.narration import lines

Target = QQuickItem | tuple[float, float]


def _smooth(value: float) -> float:
    return value * value * (3 - 2 * value)


class Stage:
    """The application under direction.

    ``rehearse`` performs every action without filming or pausing, which makes
    it quick to check the story or to reach a later scene.
    """

    def __init__(self, rehearse: bool = False) -> None:
        self.rehearse = rehearse
        self.recorder = Recorder()
        self._voice: dict[str, dict[str, Any]] = json.loads(
            config.VOICE_MANIFEST.read_text(encoding="utf-8")
        )
        self._lines = lines()
        self._told = 0
        self._part = ""
        self._voice_end = 0.0
        self._on_air = False
        self._next_frame = 0.0
        self._modifiers = Qt.KeyboardModifier.NoModifier
        self._cursor = (config.WINDOW_SIZE[0] * 0.6, config.WINDOW_SIZE[1] * 0.7)
        self._start_application()

    # -- Application -------------------------------------------------------

    def _start_application(self) -> None:
        # The theme is a user-wide preference: keep the demo's own copy so the
        # recording never changes how the user's DonkeyLens looks.
        private = translator_module._JsonSettings(config.WORK / "reel-settings.json")
        private.set_value("theme", "dark")
        translator_module._LOCALES_DIR = config.LOCALES_DIR
        i18n.set_translator(translator_module.Translator(private))

        qInstallMessageHandler(self._qt_message)
        QQuickStyle.setStyle("Material")
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar)
        QtWebEngineQuick.initialize()
        self.app = QGuiApplication(["DonkeyLens"])
        self.app.setApplicationName("DonkeyLens")
        QImageReader.setAllocationLimit(1024)
        self._translator = GettextTranslator(self.app)
        self.app.installTranslator(self._translator)

        cache = thumb_cache_dir(config.DB_PATH)
        self.settings = SettingsModel(settings_path(config.DB_PATH))
        self.results = SearchListModel(cache_dir=cache)
        exif = ExifListModel()
        folders = FolderListModel()
        thumbs = ThumbnailImageProvider()
        previews = PreviewImageProvider()
        self.controller = AppController(
            config.DB_PATH, self.results, exif, folders, self.settings,
            cache_dir=cache, thumb_provider=thumbs, preview_provider=previews,
        )
        proxy = CheckedFilterProxyModel()
        proxy.setSourceModel(self.results)
        self.controller.set_filter_proxy(proxy)
        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider("preview", previews)
        self.engine.addImageProvider("raw", RawImageProvider())
        self.engine.addImageProvider("thumb", thumbs)
        self.engine.addImageProvider("recyclebin", RecycleBinImageProvider(
            self.controller.recycle_bin_controller.stored_preview))
        context = self.engine.rootContext()
        for name, value in {
            "controller": self.controller, "searchModel": self.results,
            "filteredSearchModel": proxy, "exifModel": exif, "folderListModel": folders,
            "settingsModel": self.settings, "thirdPartyLicensesHtml": "", "userManualUrl": "",
        }.items():
            context.setContextProperty(name, value)
        self._keep_alive = (exif, folders, thumbs, previews, proxy)
        self.settings.retranslateRequested.connect(self._retranslate)
        self.engine.load(QUrl.fromLocalFile(
            str(config.ROOT / "src" / "donkeylens" / "ui" / "qml" / "Main.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("The DonkeyLens window did not load")
        window = self.engine.rootObjects()[0]
        if not isinstance(window, QQuickWindow):
            raise RuntimeError("The DonkeyLens root object is not a window")
        self.window = window
        # Frameless windows may exceed the screen; the real mouse must not interfere.
        window.setFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.WindowTransparentForInput)
        window.showNormal()
        window.setPosition(0, 0)
        window.resize(*config.WINDOW_SIZE)
        window.requestActivate()
        self.wait(1.0)
        if (window.width(), window.height()) != config.WINDOW_SIZE:
            raise RuntimeError(f"Window is {window.width()}x{window.height()}")

    @staticmethod
    def _qt_message(kind: QtMsgType, _context: object, message: str) -> None:
        if kind in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) or "Error" in message:
            print(f"  [qt] {message}")

    def _retranslate(self) -> None:
        self.app.removeTranslator(self._translator)
        self.app.installTranslator(self._translator)
        self.engine.retranslate()

    def close(self) -> None:
        self.controller.onAppClosing()
        # As in the app: the QML scene must go before the controllers it uses.
        Shiboken.delete(self.engine)

    # -- Time --------------------------------------------------------------

    def _tick(self) -> None:
        started = time.perf_counter()
        QCoreApplication.processEvents()
        if self._on_air and self.recorder.clock >= self._next_frame:
            self.recorder.add(self.window.grabWindow())
            self._next_frame += 1 / config.FPS
        time.sleep(0.002)
        if self._on_air:
            # A long stall of the UI thread should not become a frozen video.
            self.recorder.clock += min(time.perf_counter() - started, 0.08)

    def wait(self, seconds: float) -> None:
        """Let real time pass, whether or not it is filmed."""
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            self._tick()

    def pause(self, seconds: float) -> None:
        """Hold a moment for the viewer; skipped in rehearsal."""
        if self.brisk:
            self.wait(0.03)
            return
        end = self.recorder.clock + seconds
        while self.recorder.clock < end:
            self._tick()

    def until(self, ready: Callable[[], object], what: str, timeout: float = 60) -> None:
        deadline = time.perf_counter() + timeout
        while not ready():
            if time.perf_counter() > deadline:
                self.snapshot("timeout")
                raise TimeoutError(f"Timed out waiting for {what}")
            self._tick()

    @contextmanager
    def off_air(self) -> Iterator[None]:
        """Do something the viewer does not need to see; the video dissolves over it."""
        was_on_air = self._on_air
        self._on_air = False
        yield
        self.window.contentItem().update()
        self.wait(0.15)
        self._on_air = was_on_air
        if was_on_air:
            self.recorder.log("cut")

    def roll(self, part: str = "all", film: bool = True) -> None:
        """Begin a part of the video; without *film* it is only acted out."""
        self._part, self._told = part, 0
        self.recorder = Recorder(part)
        self._next_frame = self._voice_end = 0.0
        self._on_air = film and not self.rehearse
        if self._on_air:
            self.recorder.clear()
            self.recorder.log("cursor", x=self._cursor[0], y=self._cursor[1])

    def cut(self) -> None:
        """End the part and store its recording."""
        filmed, self._on_air = self._on_air, False
        if filmed:
            self.recorder.finish()

    @property
    def brisk(self) -> bool:
        """Nobody is watching, so gestures need no time (and the video clock stands still)."""
        return not self._on_air

    def idle(self) -> bool:
        app = self.controller
        return not any(app.property(name) for name in (
            "isBusy", "isSearching", "isIndexing", "isBuildingThumbs", "isBuildingPreviews",
            "isAiScanning", "folderWorkflowRunning", "imageSearchPending", "isLoadingYearCounts",
        )) and not self.controller.duplicate_controller.is_busy

    def settle(self, seconds: float = 0.4, timeout: float = 90) -> None:
        """Wait for background work and image loading to finish."""
        self.wait(0.12)
        self.until(self.idle, "background work", timeout)
        self.until(self._images_ready, "images", timeout)
        self.wait(seconds)

    def _images_ready(self) -> bool:
        return not any(
            item.metaObject().className().startswith("QQuickImage") and _is_loading(item)
            for item in self.items()
        )

    # -- Voice and titles --------------------------------------------------

    def say(self, line: str, gap: float = 0.35) -> None:
        """Start a line once the previous one is over."""
        self.hush(gap)
        self.recorder.log("voice", line=line, duration=self._voice[line]["duration"])
        self._voice_end = self.recorder.clock + self._voice[line]["duration"]

    def tell(self, opening: str, gap: float = 0.45) -> None:
        """Speak the next line of this lesson, which must begin with *opening*.

        Naming the opening words keeps the story readable and catches a script
        and narration that have drifted apart.
        """
        self._told += 1
        line = f"{self._part}.{self._told:02d}"
        if not self._lines.get(line, "").startswith(opening):
            raise LookupError(f"{line} is {self._lines.get(line)!r}, not {opening!r}")
        self.say(line, gap)

    def all_told(self) -> bool:
        return f"{self._part}.{self._told + 1:02d}" not in self._lines

    def hush(self, extra: float = 0.0) -> None:
        """Hold until the current line has been spoken."""
        self.pause(max(0.0, self._voice_end + extra - self.recorder.clock))

    def chapter(self, title: str, kicker: str = "") -> None:
        self.recorder.log("chapter", title=title, kicker=kicker)

    @contextmanager
    def card(self, name: str, **content: Any) -> Iterator[None]:
        """Cover the window with a full-screen title drawn by the compositor."""
        started = self.recorder.clock
        self.recorder.log("card", name=name, **content)
        event = self.recorder.events["card"][-1]
        yield
        event["seconds"] = self.recorder.clock - started

    # -- Finding controls --------------------------------------------------

    def items(self, within: QQuickItem | None = None) -> Iterator[QQuickItem]:
        pending = [within or self.window.contentItem()]
        while pending:
            item = pending.pop()
            if not item.isVisible() or item.opacity() <= 0.01:
                continue
            yield item
            pending.extend(reversed(item.childItems()))

    def find_all(
        self, name: str = "", text: str = "", starts: str = "",
        within: QQuickItem | None = None,
    ) -> list[QQuickItem]:
        found = []
        for item in self.items(within):
            if item.width() < 1 or item.height() < 1:
                continue
            if name and item.objectName() != name:
                continue
            if text or starts:
                label = item.property("text")
                if not isinstance(label, str):
                    continue
                label = label.replace("&", "")  # keyboard mnemonics
                if text and label != text:
                    continue
                if starts and not label.startswith(starts):
                    continue
            found.append(item)
        return found

    def find(
        self, name: str = "", text: str = "", starts: str = "",
        within: QQuickItem | None = None, index: int = 0, timeout: float = 8,
    ) -> QQuickItem:
        found: list[QQuickItem] = []

        def ready() -> bool:
            found[:] = self.find_all(name, text, starts, within)
            return len(found) > (index if index >= 0 else 0)

        self.until(ready, f"control {name or text or starts!r}", timeout)
        return found[index]

    def overlay(self) -> QQuickItem:
        """The layer that holds open menus, lists and dialogs."""
        return next(item for item in self.window.contentItem().childItems()
                    if item.metaObject().className().startswith("QQuickOverlay"))

    def object(self, name: str) -> QObject:
        found = self.window.findChild(QObject, name)
        if found is None:
            raise LookupError(f"No object named {name}")
        return found

    @property
    def pointer(self) -> tuple[float, float]:
        """Where the filmed mouse pointer is."""
        return self._cursor

    def center(self, target: Target, at: tuple[float, float] = (0.5, 0.5)) -> tuple[float, float]:
        if isinstance(target, tuple):
            return target
        point = target.mapToScene(QPointF(target.width() * at[0], target.height() * at[1]))
        return point.x(), point.y()

    # -- Camera ------------------------------------------------------------

    def look(self, target: Target, zoom: float, at: tuple[float, float] = (0.5, 0.5)) -> None:
        """Ease the camera towards a control; the compositor renders the move."""
        x, y = self.center(target, at)
        self.recorder.log("camera", x=x, y=y, zoom=zoom)

    def wide(self) -> None:
        width, height = config.WINDOW_SIZE
        self.recorder.log("camera", x=width / 2, y=height / 2, zoom=1.0)

    def frame(self, target: QQuickItem, seconds: float = 2.4, margin: float = 6) -> None:
        """Draw a highlight around a control, without touching it."""
        corner = target.mapToScene(QPointF(0, 0))
        self.recorder.log("frame", x=corner.x() - margin, y=corner.y() - margin,
                          w=target.width() + 2 * margin, h=target.height() + 2 * margin,
                          seconds=seconds)

    # -- Hands -------------------------------------------------------------

    def move(self, target: Target, at: tuple[float, float] = (0.5, 0.5)) -> None:
        end = self.center(target, at)
        start = self._cursor
        distance = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        seconds = 0.0 if self.brisk else min(1.0, 0.35 + distance / 1900)
        begun = self.recorder.clock
        self.recorder.log("cursor", x=start[0], y=start[1])
        while seconds:
            progress = min(1.0, (self.recorder.clock - begun) / seconds)
            eased = _smooth(progress)
            self._point((start[0] + (end[0] - start[0]) * eased,
                         start[1] + (end[1] - start[1]) * eased))
            if progress >= 1:
                break
            self._tick()
        self._point(end)
        self._tick()

    def _point(self, position: tuple[float, float]) -> None:
        self._cursor = position
        self._mouse(QEvent.Type.MouseMove, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
        self.recorder.log("cursor", x=position[0], y=position[1])

    def _mouse(
        self, kind: QEvent.Type, button: Qt.MouseButton, buttons: Qt.MouseButton
    ) -> None:
        """Queue a mouse event for the event loop.

        QTest would deliver it immediately while holding Python's global lock,
        which can deadlock with image providers running on other threads.
        """
        point = QPointF(*self._cursor)
        event = QMouseEvent(kind, point, point, point, button, buttons, self._modifiers)
        # Without a time, Qt takes any two clicks for a double-click.
        event.setTimestamp(int(time.monotonic() * 1000))
        QCoreApplication.postEvent(self.window, event)

    def click(self, target: Target, at: tuple[float, float] = (0.5, 0.5)) -> None:
        self._require_visible(target, at)
        self.move(target, at)
        self.pause(0.12)
        self.press()

    def _require_visible(self, target: Target, at: tuple[float, float]) -> None:
        """Refuse a click on something scrolled out of view: it would hit nothing."""
        if isinstance(target, tuple):
            return
        point = QPointF(*self.center(target, at))
        around = target.parentItem()
        while around is not None:
            if around.clip() and not around.contains(around.mapFromScene(point)):
                raise LookupError(f"{target.objectName() or target.property('text')!r} "
                                  "is scrolled out of view")
            around = around.parentItem()

    def press(self, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
        if self.brisk:
            self.wait(0.4)  # let closing dialogs go away, as on-air pacing does
        self.recorder.log("click", x=self._cursor[0], y=self._cursor[1])
        self._mouse(QEvent.Type.MouseButtonPress, button, button)
        self.pause(0.09)
        self._mouse(QEvent.Type.MouseButtonRelease, button, Qt.MouseButton.NoButton)
        self.wait(0.05)

    def shift_click(self, target: Target, at: tuple[float, float] = (0.5, 0.5)) -> None:
        self.recorder.log("keys", text="Shift + click")
        self._modifiers = Qt.KeyboardModifier.ShiftModifier
        self.click(target, at)
        self._modifiers = Qt.KeyboardModifier.NoModifier

    def right_click(self, target: Target, at: tuple[float, float] = (0.5, 0.5)) -> None:
        self.move(target, at)
        self.pause(0.12)
        self.press(Qt.MouseButton.RightButton)

    def pretend_click(self, target: Target) -> None:
        """Show a click that would open a native file dialog, without opening it."""
        self.move(target)
        self.pause(0.12)
        self.recorder.log("click", x=self._cursor[0], y=self._cursor[1])
        self.pause(0.25)

    def type(self, text: str, per_key: float = 0.055) -> None:
        for character in text:
            focus = self.window.activeFocusItem()
            if focus is None:
                raise RuntimeError("Nothing has keyboard focus")
            self._key(Qt.Key.Key_unknown, character)
            self.pause(per_key)

    def key(self, key: Qt.Key) -> None:
        self._key(key)
        self.wait(0.05)

    def shortcut(self, shown: str, *names: str) -> None:
        """Press a keyboard shortcut and show it to the viewer.

        Queued key events do not pass Qt's shortcut map, so the enabled
        ``Shortcut`` object is activated itself.
        """
        self.recorder.log("keys", text=shown)
        self.pause(0.25)
        wanted: set[str] = set()
        for name in names or (shown,):
            wanted |= _key_names(name)
        for item in self.window.findChildren(QObject):
            if item.metaObject().className() != "QQuickShortcut" or not item.property("enabled"):
                continue
            if wanted & self._sequences(item):
                timer = QTimer()  # fires from the event loop, like a real key press
                timer.setSingleShot(True)
                timer.timeout.connect(item.activated)  # type: ignore[attr-defined]
                timer.start(0)
                self.wait(0.1)
                return
        raise LookupError(f"No enabled shortcut for {shown}")

    @staticmethod
    def _sequences(shortcut: QObject) -> set[str]:
        # Standard keys such as "find next" arrive as numbers.
        standard = [QKeySequence.StandardKey(value) for value in shortcut.property("sequences")
                    if isinstance(value, int)]
        return {shortcut.property("portableText")}.union(
            *({sequence.toString() for sequence in QKeySequence.keyBindings(key)}
              for key in standard))

    def _key(self, key: Qt.Key, text: str = "") -> None:
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QCoreApplication.postEvent(
                self.window, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, text))

    def replace_text(self, field: QQuickItem, text: str) -> None:
        self.click(field, at=(0.2, 0.5))
        field.metaObject().invokeMethod(field, "selectAll")
        self.type(text)

    def scroll(self, flickable: QObject, to: float, seconds: float = 0.9) -> None:
        """Glide a scroll view to a content position."""
        start = float(flickable.property("contentY"))
        begun = self.recorder.clock
        while not self.brisk:
            progress = min(1.0, (self.recorder.clock - begun) / seconds)
            flickable.setProperty("contentY", start + (to - start) * _smooth(progress))
            if progress >= 1:
                break
            self._tick()
        flickable.setProperty("contentY", to)
        self.wait(0.05)

    # -- Debugging ---------------------------------------------------------

    def snapshot(self, name: str) -> Path:
        target = config.WORK / "snapshots"
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"{name}.png"
        self.window.grabWindow().save(str(path))
        return path


def _key_names(name: str) -> set[str]:
    """Key combinations for "Ctrl+T", or for a standard key such as "FindNext"."""
    if name in QKeySequence.StandardKey.__members__:
        bindings = QKeySequence.keyBindings(QKeySequence.StandardKey[name])
        return {sequence.toString() for sequence in bindings}
    return {QKeySequence(name).toString()}


def _is_loading(image: QQuickItem) -> bool:
    context = qmlContext(image)
    if context is None:  # icons created by Qt itself
        return False
    value: Any = QQmlExpression(context, image, "status === Image.Loading").evaluate()
    return bool(value[0] if isinstance(value, tuple) else value)

