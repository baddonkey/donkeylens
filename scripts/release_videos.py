"""Collect the videos that every release carries, because the README links to them."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

VIDEOS = ("donkeylens-reel.mp4", "donkeylens-training.mp4")


def add_video_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--video", action="append", default=[], type=Path, metavar="PATH",
        help=f"Publish a new version of {' or '.join(VIDEOS)}; repeat for both. "
             "Other videos are copied from the latest release",
    )


def check_replacements(paths: Sequence[Path]) -> dict[str, Path]:
    replacements: dict[str, Path] = {}
    for path in paths:
        if path.name not in VIDEOS:
            raise RuntimeError(f"Unexpected video name {path.name}: expected {' or '.join(VIDEOS)}")
        if path.name in replacements:
            raise RuntimeError(f"{path.name} is given more than once")
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty video: {path}")
        replacements[path.name] = path.resolve()
    return replacements


def collect_videos(
    repo: str, directory: Path, paths: Sequence[Path], gh: Callable[..., object],
) -> list[Path]:
    """Return all videos: the given files, and the latest release's copy of the rest.

    Call this before creating a release, while the previous one is still the latest.
    """
    replacements = check_replacements(paths)
    carried = [name for name in VIDEOS if name not in replacements]
    if carried:
        patterns = [part for name in carried for part in ("--pattern", name)]
        gh("release", "download", "--repo", repo, *patterns, "--dir", str(directory))
    videos = [replacements.get(name, directory / name) for name in VIDEOS]
    for video in videos:
        if not video.is_file() or video.stat().st_size == 0:
            raise RuntimeError(f"The latest release has no {video.name}; provide it with --video")
    return videos
