"""The spoken script: one entry per caption, in the order it is heard."""

from __future__ import annotations

from product_reel import config

LINES: dict[str, str] = {
    "intro_1": "Every photo remembers something. The hard part is finding it again.",
    "intro_2": "Meet DonkeyLens: a calm, private home for your photo library, on your own computer.",
    "vault_1": "You begin with a passphrase. It encrypts your index, your thumbnails, and your AI data.",
    "vault_2": "No account, no cloud. Indexing and search run right here.",
    "folders_1": "Next, point it at the folders you already have. Your originals stay exactly where they are.",
    "folders_2": "A single scan reads the metadata, builds previews, and gets everything ready for AI search.",
    "folders_3": "And if you like more control, Expert mode shows you every step.",
    "search_1": "Now, let's search. Type anything: a place, a camera, a lens.",
    "search_2": "Then narrow it down: by file type, by date, or by folder.",
    "search_3": "For precise questions there's a full search syntax, just one hover away.",
    "details_1": "Every result opens with a large preview. Zoom in, right down to the feathers.",
    "details_2": "Below it you'll find all the metadata, neatly listed and easy to search.",
    "details_3": "And if a photo knows where it was taken, the map is only a click away.",
    "ai_1": "But sometimes, you don't remember the metadata. You remember the picture.",
    "ai_2": "So, just describe it. A castle by a lake.",
    "ai_3": "The AI works entirely on your computer, and you choose how strict it should be.",
    "ai_4": "Hybrid search brings both worlds together: metadata and meaning, in one ranked list.",
    "similar_1": "Found one you love? Ask for similar photos, and its closest relatives appear.",
    "browse_1": "If you'd rather wander, Browse follows your folders, just as you arranged them. Videos included.",
    "sets_1": "Mark the photos you like, and gather them in an Image Set.",
    "sets_2": "Sets are only references. Nothing is copied, and nothing is moved.",
    "sets_3": "Save a filter with a set, and you can refresh it whenever your library grows.",
    "tags_1": "Add your own tags and descriptions. They live in small sidecar files, so your originals stay untouched.",
    "tags_2": "And when a whole set belongs together, copy them across in one go.",
    "export_1": "When it's time to share, create derivatives: your formats, your sizes, your choice of metadata.",
    "export_2": "One click, and fresh copies are ready, tags included.",
    "duplicates_1": "Over the years, copies pile up. DonkeyLens finds exact duplicates, resized versions, and visual look-alikes.",
    "duplicates_2": "Compare them side by side, and decide for yourself.",
    "duplicates_3": "Nothing moves until you confirm.",
    "bin_1": "And if you change your mind, the Recycle Bin puts things back where they were.",
    "mcp_1": "Working with an AI assistant? The optional MCP server lets it see your selection, and help with tags and descriptions.",
    "language_1": "DonkeyLens speaks German, French, Italian, Romansh, and of course, English.",
    "outro_1": "Find it by its data. Find it by its meaning. And keep it yours.",
    "outro_2": "DonkeyLens. Free and open source, for Windows, macOS, and Linux.",
}

# Spellings that make the voice say product terms correctly; captions keep the original.
PRONUNCIATION: dict[str, str] = {
    "DonkeyLens": "Donkey Lens",
    "MCP": "M C P",
    "macOS": "mac O S",
    "Romansh": "Romansch",
    "ExifTool": "Exif Tool",
    "EXIF": "Exif",
    "JSON": "Jason",
    "PNG": "P N G",
    "TIFF": "tiff",
    "dot DonkeyLens": "dot Donkey Lens",
}


def lines() -> dict[str, str]:
    """The captions of the production being made."""
    if config.PRODUCTION == "training":
        from product_reel.training_narration import TRAINING_LINES

        return TRAINING_LINES
    return LINES


def spoken(text: str) -> str:
    for written, said in PRONUNCIATION.items():
        text = text.replace(written, said)
    return text
