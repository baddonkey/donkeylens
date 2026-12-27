# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["kokoro-onnx==0.4.9", "soundfile==0.13.1", "numpy<3"]
# ///
"""Speak a list of lines with the local Kokoro voice (run through ``uv run``).

Kept apart from the app environment because its dependencies need an older
Python. Reads a JSON job file: model, voices, voice, speed, lines[{text, file}].
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile  # type: ignore
from kokoro_onnx import Kokoro  # type: ignore


def trim(audio: np.ndarray, rate: int) -> np.ndarray:
    """Drop silence around the line; the timeline decides the pauses."""
    loud = np.flatnonzero(np.abs(audio) > 0.004)
    if loud.size == 0:
        raise ValueError("The voice produced silence")
    margin = int(0.06 * rate)
    return audio[max(0, loud[0] - margin) : loud[-1] + 2 * margin]


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    kokoro = Kokoro(job["model"], job["voices"])
    language = "en-gb" if job["voice"].startswith("b") else "en-us"
    for line in job["lines"]:
        audio, rate = kokoro.create(
            line["text"], voice=job["voice"], speed=job["speed"], lang=language
        )
        soundfile.write(line["file"], trim(audio, rate), rate, subtype="PCM_16")
        print(f"  {Path(line['file']).name}: {line['text']}", flush=True)


if __name__ == "__main__":
    main()
