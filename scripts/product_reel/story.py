"""The storyboard: what is said and done in each scene, in order."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QMetaObject, Qt, QUrl
from PySide6.QtQuick import QQuickItem

from product_reel import config
from product_reel.stage import Stage

SEARCH, BROWSE, SETS, DUPLICATES, BIN, FOLDERS, EXPORT, SETTINGS = range(8)


# -- Shared moves --------------------------------------------------------------

def open_tab(s: Stage, tab: int) -> None:
    s.wide()
    button = s.find(name=f"mainTab-{tab}")
    for _ in range(3):
        s.click(button)
        s.wait(0.2)
        if button.property("checked"):
            return
    raise RuntimeError(f"Tab {tab} did not open")


def search(s: Stage, text: str) -> None:
    s.replace_text(s.find(name="searchField"), text)
    s.pause(0.2)
    s.key(Qt.Key.Key_Return)
    s.settle(0.3)


def card(s: Stage, filename: str, list_name: str = "resultsList") -> QQuickItem:
    """The result card showing a file."""
    item: QQuickItem | None = s.find(starts=filename, within=s.find(name=list_name))
    while item is not None and item.height() < 200:
        item = item.parentItem()
    if item is None:
        raise LookupError(f"No result card for {filename}")
    return item


def checkbox(card_item: QQuickItem, s: Stage) -> QQuickItem:
    return next(item for item in s.items(card_item)
                if item.metaObject().className().removeprefix("QQuick").startswith("CheckBox"))


def choose(s: Stage, combo: QQuickItem, label: str) -> None:
    """Pick an entry from an open-and-select list, by its visible text."""
    s.click(combo)
    s.wait(0.25)
    s.pause(0.25)
    s.click(s.find(text=label, within=s.overlay()))
    s.wait(0.25)


def combo_showing(s: Stage, value: str) -> QQuickItem:
    """The selection list that currently displays a value."""
    found: list[QQuickItem] = []

    def ready() -> bool:
        found[:] = [item for item in s.items() if item.property("displayText") == value]
        return bool(found)

    s.until(ready, f"a list showing {value!r}", 8)
    return found[0]


def zoom_preview(s: Stage, zoom: float, focus: tuple[float, float], seconds: float) -> None:
    """Zoom the photo itself, as the pinch gesture does."""
    host, flick = s.find(name="previewHost"), s.find(name="previewFlick")
    start = float(host.property("_zoom"))
    begun = s.recorder.clock
    while True:
        progress = 1.0 if s.brisk else min(1.0, (s.recorder.clock - begun) / seconds)
        value = start + (zoom - start) * progress * progress * (3 - 2 * progress)
        host.setProperty("_zoom", value)
        for axis, size, position in (("contentX", host.width(), focus[0]),
                                     ("contentY", host.height(), focus[1])):
            offset = position * size * value - size / 2
            flick.setProperty(axis, max(0.0, min(offset, size * value - size)))
        if progress >= 1:
            return
        s.wait(0.005)


# -- Scenes ----------------------------------------------------------------------

def intro(s: Stage) -> None:
    s.wide()
    with s.card("intro"):
        s.pause(0.9)
        s.say("intro_1", gap=0)
        s.say("intro_2", gap=0.5)
        s.hush(1.0)


def vault(s: Stage) -> None:
    fields = [item for item in s.items() if item.property("placeholderText")]
    s.chapter("Private by design")
    s.look((960, 545), 1.7)
    s.say("vault_1", gap=0.2)
    s.click(fields[0])
    s.type(config.DB_PASSPHRASE)
    s.click(fields[1])
    s.type(config.DB_PASSPHRASE)
    s.say("vault_2")
    s.click(s.find(text="Create Database"))
    s.until(lambda: not s.controller.property("isLocked"), "the new database")
    s.wide()
    s.hush(0.2)


def folders(s: Stage) -> None:
    s.chapter("Your folders")
    s.say("folders_1")
    open_tab(s, FOLDERS)
    s.pause(0.3)
    s.pretend_click(s.find(text="Add Folder"))
    first, *others = sorted(path for path in config.PHOTOS.iterdir() if path.is_dir())
    s.controller.addIndexedFolder(QUrl.fromLocalFile(str(first)).toString())
    s.pause(0.5)
    for folder in others:
        s.controller.addIndexedFolder(QUrl.fromLocalFile(str(folder)).toString())
        s.pause(0.35)
    s.say("folders_2")
    s.pause(1.2)
    s.look((960, 990), 1.25)
    s.hush()
    with s.off_air():
        s.settle(timeout=900)  # the first run may download the AI model
    s.wide()
    s.pause(0.5)
    s.say("folders_3")
    s.click(s.find(name="expertModeButton"))
    s.pause(0.2)
    s.look((1500, 240), 1.35)
    s.hush(0.3)
    s.click(s.find(name="basicModeButton"))
    s.wide()


def metadata_search(s: Stage) -> None:
    s.chapter("Search everything")
    s.say("search_1")
    open_tab(s, SEARCH)
    s.settle(0.1)
    s.look((620, 330), 1.4)
    search(s, "Switzerland")
    s.pause(0.7)
    search(s, "Sony FE 200")
    s.hush(0.2)
    s.click(s.find(name="clearSearchButton"))
    s.settle(0.1)
    s.say("search_2")
    s.click(s.find(starts="MP4"))
    s.settle(0.1)
    s.pause(0.4)
    s.click(s.find(text="All"))
    s.settle(0.1)
    s.click(s.find(text="2021").parentItem(), at=(0.5, 0.85))
    s.settle(0.1)
    s.pause(0.3)
    choose_folder(s, "Wildlife")
    s.settle(0.1)
    s.say("search_3")
    s.wide()
    s.look((900, 420), 1.25)
    s.move(s.find(text="?"))
    s.hush(0.8)
    s.controller.clearSearchFolderFilters()
    s.controller.clearDateFilter()
    s.controller.setExtFilter("")


def choose_folder(s: Stage, name: str) -> None:
    combo = s.find(name="folderMultiCombo")
    s.click(combo)
    s.pause(0.3)
    s.click(s.find(text=name, within=s.overlay()), at=(0.1, 0.5))
    s.pause(0.3)
    QMetaObject.invokeMethod(s.window, "closeFolderFilterPopup")


def details(s: Stage) -> None:
    s.chapter("Every detail")
    with s.off_air():
        search(s, "golden eagle")
    s.wide()
    s.say("details_1")
    s.click(card(s, "016"), at=(0.45, 0.3))
    s.settle(0.1)
    s.move(s.find(name="previewHost"), at=(0.5, 0.45))
    zoom_preview(s, 4.0, (0.5, 0.42), 2.6)
    s.hush(0.2)
    zoom_preview(s, 1.0, (0.5, 0.5), 0.9)
    s.say("details_2")
    s.look((960, 930), 1.45)
    s.move((1300, 960))
    s.hush(0.3)
    s.say("details_3")
    s.wide()
    search(s, "iPhone")
    s.look((420, 860), 1.5)
    s.move(s.find(text="OpenStreetMap"))
    s.hush(0.5)


def ai_search(s: Stage) -> None:
    s.chapter("AI search")
    s.wide()
    s.say("ai_1")
    with s.off_air():
        s.controller.search("")
        s.settle()
    s.hush()
    s.look((620, 330), 1.35)
    s.click(s.find(text="AI"))
    s.say("ai_2")
    search(s, "a castle by a lake")
    s.wide()
    s.hush(0.5)
    s.say("ai_3")
    s.look((620, 330), 1.35)
    s.click(s.find(text="Fine"))
    s.settle(0.1)
    s.pause(0.5)
    search(s, "a person under the milky way")
    s.wide()
    s.hush(1.1)
    s.say("ai_4")
    s.click(s.find(name="hybridSearchModeButton"))
    s.settle(0.1)
    s.click(s.find(text="Normal"))
    search(s, "golden eagle")
    s.hush(0.6)


def similar(s: Stage) -> None:
    s.chapter("Find similar")
    s.say("similar_1")
    s.click(card(s, "015"), at=(0.45, 0.3))
    s.settle(0.1)
    s.click(s.find(name="findSimilarButton"))
    s.settle(0.1)
    s.look((620, 400), 1.25)
    s.hush(0.3)
    s.click(card(s, "010"), at=(0.45, 0.3))
    s.settle(0.1)
    s.wide()
    s.pause(1.2)


def browse(s: Stage) -> None:
    s.chapter("Browse")
    s.say("browse_1")
    open_tab(s, BROWSE)
    s.settle(0.1)
    tree = s.find(name="browseTreeList")
    s.click(s.find(text="Night Sky", within=tree))
    s.settle(0.1)
    s.click(card(s, "035", "browseImageList"), at=(0.5, 0.3))
    s.settle(0.1)
    s.pause(0.9)
    s.click(s.find(text="Castles", within=tree))
    s.settle(0.1)
    s.click(card(s, "Chillon pan", "browseImageList"), at=(0.5, 0.3))
    s.settle(0.1)
    s.hush(0.6)


def sets(s: Stage) -> None:
    s.chapter("Image Sets")
    with s.off_air():
        open_tab(s, SEARCH)
        s.settle()
        s.click(s.find(text="EXIF"))
        search(s, "vulture")
    s.say("sets_1")
    s.look((480, 480), 1.3)
    for prefix in ("010e", "011"):
        s.click(checkbox(card(s, prefix), s))
        s.pause(0.15)
    open_tab(s, SETS)
    s.click(s.find(name="createImageSetButton"))
    s.wait(0.3)
    s.click(s.find(name="createSetNameField"))
    s.type("Alpine Wings")
    s.click(s.find(name="confirmCreateSetButton"))
    s.wait(0.3)
    s.click(s.find(text="Alpine Wings", within=s.find(name="setList")))
    choose(s, s.find(name="imageSetTargetScope"), "Marked images")
    s.click(s.find(name="addImageSetMembersButton"))
    s.settle(0.1)
    s.say("sets_2")
    s.hush(0.2)
    s.say("sets_3")
    s.look((960, 330), 1.3)
    s.click(s.find(text="Save current Search"))
    s.pause(0.5)
    s.click(s.find(name="addSetFilterMatchesButton"))
    s.until(lambda: not s.controller.property("imageSetOperationRunning"), "set matches")
    s.settle(0.1)
    s.wide()
    s.hush(0.6)


def tagging(s: Stage) -> None:
    s.chapter("Tags and descriptions")
    s.say("tags_1")
    s.click(s.find(starts="010a", within=s.find(name="imageSetMemberList")))
    s.settle(0.1)
    s.click(s.find(name="taggingWorkbenchButton"))
    s.wait(0.5)
    s.look((1500, 420), 1.35)
    field = s.find(name="freeTagField")
    for tag in ("Bearded Vulture", "Swiss Alps"):
        s.click(field)
        s.type(tag, 0.04)
        s.click(s.find(name="addFreeTagButton"))
        s.pause(0.25)
    s.click(s.find(name="descriptionDraftEditor"))
    s.type("Gliding along the cliffs on a clear winter day.", 0.03)
    s.click(s.find(name="saveDescriptionButton"))
    s.hush(0.3)
    s.say("tags_2")
    s.click(s.find(name="taggingDrawerCloseButton"))
    s.wait(0.4)
    s.click(s.find(name="copyTaggingWorkbenchButton"))
    s.wait(0.6)
    s.click(s.find(name="copyTagsButton"))
    s.settle(0.2)
    s.hush(0.4)
    s.click(s.find(name="taggingDrawerCloseButton"))
    s.wait(0.3)
    s.wide()


def export(s: Stage) -> None:
    s.chapter("Share copies")
    s.say("export_1")
    open_tab(s, EXPORT)
    s.pause(0.4)
    s.click(s.find(starts="Web JPEG"))
    s.pause(0.5)
    s.look((1500, 480), 1.3)
    # "Custom" metadata is the choice that carries tags and descriptions over.
    choose(s, s.find(name="derivativeFlavourMetadataCombo"), "Custom")
    s.hush(0.3)
    open_tab(s, SETS)
    s.click(s.find(text="Action"))
    s.pause(0.4)
    s.click(s.find(starts="Generate Tagged Derivatives for Current"))
    s.wait(0.4)
    dialog = s.object("derivativeExportDialog")
    dialog.setProperty("outputDirectoryText", str(config.EXPORTS))
    s.pause(0.5)
    s.click(s.find(text="Select None"))
    s.click(s.find(starts="Web JPEG", within=s.overlay()).parentItem().parentItem(), at=(0.02, 0.5))
    s.pause(0.5)
    s.say("export_2")
    s.click(s.find(name="derivativeExportStartButton"))
    s.wait(0.3)
    s.until(lambda: not s.controller.property("isExportingDerivatives"), "the export")
    s.hush(0.5)
    s.click(s.find(text="Close"))


def duplicates(s: Stage) -> None:
    s.chapter("Tidy up duplicates")
    s.say("duplicates_1")
    open_tab(s, DUPLICATES)
    s.settle(0.1)
    s.click(s.find(starts="Visual"), at=(0.08, 0.5))
    s.pause(0.3)
    s.click(s.find(name="duplicateScanButton"))
    s.settle(0.2)
    s.hush(0.2)
    s.say("duplicates_2")
    s.click(s.find(starts="001 Chateau", within=s.find(name="duplicateGroupList")))
    s.settle(0.2)
    s.hush(0.2)
    s.click(s.find(name="duplicateBin-1"))
    s.settle(0.2)
    s.say("duplicates_3")
    s.click(s.find(name="duplicateApplyButton"))
    s.wait(0.4)
    s.pause(1.0)
    s.click(s.find(starts="Move 1 file"))
    s.settle(0.3)
    s.hush(0.4)


def recycle_bin(s: Stage) -> None:
    s.chapter("Recycle Bin")
    s.say("bin_1")
    open_tab(s, BIN)
    s.settle(0.2)
    s.pause(0.9)
    s.click(s.find(name="binRestoreEntry"))
    s.settle(0.2)
    s.hush(0.5)


def assistants(s: Stage) -> None:
    s.chapter("Works with AI assistants")
    s.say("mcp_1")
    open_tab(s, SETTINGS)
    flick = settings_view(s)
    toggle = s.object("mcpEnabledSwitch")
    assert isinstance(toggle, QQuickItem)
    s.scroll(flick, position_in(toggle, flick) - 420, 1.6)
    s.look((620, 540), 1.35)
    s.click(toggle, at=(0.08, 0.5))
    s.wait(0.5)
    s.hush(0.6)
    s.wide()


def settings_view(s: Stage) -> QQuickItem:
    view = s.object("settingsScrollView").property("contentItem")
    assert isinstance(view, QQuickItem)
    return view


def position_in(item: QQuickItem, flick: QQuickItem) -> float:
    return item.mapToItem(flick, 0.0, 0.0).y() + float(flick.property("contentY"))


def languages(s: Stage) -> None:
    s.chapter("Five languages")
    flick = settings_view(s)
    theme = s.object("themeCombo")
    assert isinstance(theme, QQuickItem)
    s.scroll(flick, position_in(theme, flick) - 420, 1.0)
    s.say("language_1")
    s.pause(0.4)
    choose(s, combo_showing(s, "English"), "Deutsch")
    # Changing the language returns the app to the Search tab, where the
    # translated screen is easy to compare: dissolve through the others there.
    s.settle(0.1)
    s.look((560, 330), 1.3)
    s.pause(1.1)
    for code in ("fr", "it", "rm", "en"):
        with s.off_air():
            s.settings.setProperty("language", code)
            s.settle()
        s.pause(1.0)
    s.hush(0.4)
    s.wide()


def outro(s: Stage) -> None:
    with s.off_air():
        open_tab(s, SEARCH)
        s.settle()
        search(s, "")
        search(s, "Chillon")
    s.chapter("")
    s.say("outro_1")
    s.hush(0.4)
    with s.card("outro"):
        s.pause(0.5)
        s.say("outro_2")
        s.hush(3.5)


SCENES: tuple[Callable[[Stage], None], ...] = (
    intro, vault, folders, metadata_search, details, ai_search, similar, browse, sets,
    tagging, export, duplicates, recycle_bin, assistants, languages, outro,
)
