#!/usr/bin/env python3
"""Build a short video and README animation from full-window application captures."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import subprocess
import sys

import av
import numpy as np
from PIL import Image


_ROOT = Path(__file__).resolve().parent.parent
_SCREENSHOTS = _ROOT / "docs" / "screenshots"
_OUTPUT = _SCREENSHOTS / "donkeylens-demo.mp4"
_POSTER = _SCREENSHOTS / "donkeylens-demo-poster.png"
_ANIMATION = _SCREENSHOTS / "donkeylens-demo.webp"
_SIZE = (1920, 1080)
_ANIMATION_SIZE = (1280, 720)
_FRAME_RATE = 15
_FRAMES_PER_SCENE = 30
_TRANSITION_STEPS = 6

_SCENES = (
    "demo_indexed_folders.png",
    "demo_exif_results.png",
    "demo_ai_mode.png",
    "demo_browse_tab.png",
)


def _load_scenes() -> list[Image.Image]:
    scenes = [
        Image.open(_SCREENSHOTS / filename).convert("RGB") for filename in _SCENES
    ]
    for filename, scene in zip(_SCENES, scenes, strict=True):
        if scene.size != _SIZE:
            raise ValueError(f"{filename} must be {_SIZE}, got {scene.size}")
    return scenes


def _animation_frames(scenes: list[Image.Image]):
    for index, scene in enumerate(scenes):
        for _ in range(_FRAMES_PER_SCENE):
            yield scene
        if index + 1 < len(scenes):
            next_scene = scenes[index + 1]
            for step in range(1, _TRANSITION_STEPS + 1):
                yield Image.blend(scene, next_scene, step / (_TRANSITION_STEPS + 1))


def write_animation(scenes: list[Image.Image], output: Path) -> None:
    """Write a looping WebP, which GitHub plays inline in the README."""
    resized = [scene.resize(_ANIMATION_SIZE, Image.Resampling.LANCZOS) for scene in scenes]
    frame_ms = round(1000 / _FRAME_RATE)
    frames: list[Image.Image] = []
    durations: list[int] = []
    for index, scene in enumerate(resized):
        frames.append(scene)
        durations.append(_FRAMES_PER_SCENE * frame_ms)
        next_scene = resized[(index + 1) % len(resized)]
        for step in range(1, _TRANSITION_STEPS + 1):
            frames.append(Image.blend(scene, next_scene, step / (_TRANSITION_STEPS + 1)))
            durations.append(frame_ms)
    frames[0].save(
        output,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        quality=85,
        method=6,
        # Full frame at every scene, so no traces of the previous one remain.
        kmin=_TRANSITION_STEPS,
        kmax=_TRANSITION_STEPS + 1,
    )


def build_demo() -> tuple[Path, Path, Path]:
    subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "take_screenshots.py"), "--demo-only"],
        cwd=_ROOT,
        check=True,
    )
    scenes = _load_scenes()
    scenes[_SCENES.index("demo_exif_results.png")].save(_POSTER, format="PNG", optimize=True)
    write_animation(scenes, _ANIMATION)

    _OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    container = av.open(str(_OUTPUT), mode="w", options={"movflags": "+faststart"})
    stream = container.add_stream("libx264", rate=_FRAME_RATE)
    stream.width, stream.height = _SIZE
    stream.pix_fmt = "yuv420p"
    stream.options = {"crf": "18", "preset": "medium"}

    for frame_index, image in enumerate(_animation_frames(scenes)):
        video_frame = av.VideoFrame.from_ndarray(np.asarray(image), format="rgb24")
        video_frame.pts = frame_index
        video_frame.time_base = Fraction(1, _FRAME_RATE)
        for packet in stream.encode(video_frame):
            container.mux(packet)

    for packet in stream.encode():
        container.mux(packet)
    container.close()
    return _OUTPUT, _POSTER, _ANIMATION


if __name__ == "__main__":
    video, poster, animation = build_demo()
    print(f"Created {video.relative_to(_ROOT)} ({video.stat().st_size:,} bytes)")
    print(f"Created {poster.relative_to(_ROOT)} ({poster.stat().st_size:,} bytes)")
    print(f"Created {animation.relative_to(_ROOT)} ({animation.stat().st_size:,} bytes)")