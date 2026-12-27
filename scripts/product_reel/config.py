"""Locations and constants shared by every stage of the product reel."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DATA = ROOT / "tests" / "sample-data"

# Everything regenerable lives here; build/ is git-ignored.
WORK = ROOT / "build" / "product-reel"
VOICE_DIR = WORK / "voice"
VOICE_MANIFEST = VOICE_DIR / "manifest.json"
MODEL_DIR = WORK / "models"
LOCALES_DIR = WORK / "locales"
CAPTURE_DIR = WORK / "capture"
TIMELINE = CAPTURE_DIR / "timeline.json"
OUTPUT = WORK / "donkeylens-reel.mp4"

# The demo database is a normal named database, so it can be opened after the
# recording with ``donkeylens --db reel-demo``. It never touches other databases.
DB_NAME = "reel-demo"
DB_DIR = Path.home() / ".donkeylens" / "data" / DB_NAME
DB_PATH = DB_DIR / f"{DB_NAME}.db"
DB_PASSPHRASE = "donkey-lens-demo"

# File paths are visible in the app, so the demo library sits in a neutral
# place instead of a home directory that would show a user name on screen.
_SHARED = Path("/Users/Shared") if sys.platform == "darwin" else Path(tempfile.gettempdir())
DEMO_HOME = _SHARED / "DonkeyLens Demo"
PHOTOS = DEMO_HOME / "Photos"
EXPORTS = DEMO_HOME / "Exports"

# Directories the reel creates carry this marker; nothing else is ever deleted.
MARKER = ".donkeylens-product-reel"

WINDOW_SIZE = (1920, 1080)  # logical pixels; captured at the display's scale factor
VIDEO_SIZE = (2560, 1440)
FPS = 30
VOICE = "am_michael"
VOICE_SPEED = 0.94
