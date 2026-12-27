"""Prepare the demo photo library and an empty, separate demo database."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

from product_reel import config

_ALBUMS = {
    "Castles": "schweiz/Schl\u00f6sser",
    "Night Sky": "schweiz/Sky",
    "Wildlife": "schweiz/Wildlife",
    "Computer Museum": "gps",
}

# Some samples carry no capture date, so the app falls back to the file date.
# A fresh checkout would date them all today and flatten the timeline.
_FILE_YEARS = {"Castles": 2023, "Night Sky": 2024, "Wildlife": 2022}


def _set_file_year(path: Path, year: int) -> None:
    moment = datetime(year, 8, 12, 21, 30).timestamp()
    os.utime(path, (moment, moment))


def _claim_empty(directory: Path) -> None:
    """Recreate *directory*, refusing to delete anything the reel did not create."""
    if directory.exists():
        if not (directory / config.MARKER).exists():
            raise RuntimeError(f"{directory} exists but was not created by the DonkeyLens video scripts")
        shutil.rmtree(directory)
    directory.mkdir(parents=True)
    (directory / config.MARKER).write_text("Created by the DonkeyLens video scripts\n")


def _find(folder: Path, prefix: str) -> Path:
    return next(path for path in sorted(folder.rglob("*.jpg")) if path.name.startswith(prefix))


def _write_clip(photo: Path, output: Path) -> None:
    """Make a short panning video, so the library also holds a clip with clear rights."""
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-r", "30", "-i", str(photo), "-vf",
        "scale=2400:-2,loop=loop=179:size=1,crop=1920:1080:x='(iw-ow)*n/180':y='(ih-oh)/2',"
        "setsar=1,format=yuv420p",
        "-c:v", "libx264", "-crf", "20", "-metadata", "creation_time=2023-10-08T18:20:00Z",
        str(output),
    ], check=True)


def build_library() -> None:
    _claim_empty(config.DEMO_HOME)
    config.EXPORTS.mkdir()
    for album, source in _ALBUMS.items():
        shutil.copytree(config.SAMPLE_DATA / source, config.PHOTOS / album)
    for album, year in _FILE_YEARS.items():
        for photo in (config.PHOTOS / album).iterdir():
            _set_file_year(photo, year)
    castle = _find(config.PHOTOS / "Castles", "001")
    _write_clip(castle, config.PHOTOS / "Castles" / "Chillon pan Photo by Giles Laurent.mp4")

    # Two byte-identical copies and one smaller re-export for the duplicate review.
    backup = config.PHOTOS / "Phone Backup"
    backup.mkdir()
    shutil.copy2(_find(config.PHOTOS / "Wildlife", "014"), backup / "Red Deer copy.jpg")
    shutil.copy2(_find(config.PHOTOS / "Wildlife", "016"), backup / "Golden Eagle copy.jpg")
    with Image.open(castle) as image:
        image.convert("RGB").resize((1200, 800)).save(backup / "Chillon small.jpg", quality=80)
    _set_file_year(backup / "Chillon small.jpg", 2023)
    if config.PRODUCTION == "training":
        _add_training_extras(castle, backup)


def _add_training_extras(castle: Path, backup: Path) -> None:
    """Material the lessons need: embedded keywords, and a group of three versions."""
    with Image.open(castle) as image:
        image.convert("RGB").resize((900, 600)).save(backup / "Chillon tiny.jpg", quality=70)
    _set_file_year(backup / "Chillon tiny.jpg", 2023)
    ibex = _find(config.PHOTOS / "Wildlife", "002")
    subprocess.run([
        "exiftool", "-q", "-overwrite_original", "-P", "-codedcharacterset=utf8",
        *(f"-{field}={tag}" for tag in ("Alpine Ibex", "Wildlife", "To sort")
          for field in ("XMP-dc:Subject", "IPTC:Keywords")),
        "-XMP-dc:Description=Exported from my old photo program.", str(ibex),
    ], check=True)


def _seed_ai_model() -> None:
    """Clone an already downloaded AI model instead of fetching 1.4 GB again."""
    cached = config.DB_DIR.parent / "index" / "open_clip"
    if not cached.is_dir():
        print("The first AI scan will download the search model (about 1.4 GB).")
        return
    target = config.DB_DIR / "open_clip"
    if sys.platform == "darwin":  # copy-on-write: instant and takes no extra space
        subprocess.run(["cp", "-Rc", str(cached), str(target)], check=True)
    else:
        shutil.copytree(cached, target, symlinks=True)


def reset_database() -> None:
    _claim_empty(config.DB_DIR)
    _seed_ai_model()


def compile_translations() -> None:
    """Compile the .po catalogs outside the source tree for the language scene."""
    from babel.messages.mofile import write_mo
    from babel.messages.pofile import read_po

    source = config.ROOT / "src" / "donkeylens" / "i18n" / "locales"
    for po_file in source.glob("*/LC_MESSAGES/donkeylens.po"):
        target = config.LOCALES_DIR / po_file.relative_to(source).with_suffix(".mo")
        target.parent.mkdir(parents=True, exist_ok=True)
        with po_file.open("rb") as stream:
            catalog = read_po(stream)
        with target.open("wb") as stream:
            write_mo(stream, catalog)
