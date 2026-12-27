"""Turn the narration into WAV files, reusing lines that did not change."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

from product_reel import config
from product_reel.narration import lines as narration_lines
from product_reel.narration import spoken

_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_MODEL_FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}

_PROCESSES = 3


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _ensure_models() -> None:
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, checksum in _MODEL_FILES.items():
        target = config.MODEL_DIR / name
        if target.exists() and _sha256(target) == checksum:
            continue
        print(f"Downloading voice model {name} ...")
        partial = target.with_suffix(".part")
        urllib.request.urlretrieve(_RELEASE + name, partial)
        if _sha256(partial) != checksum:
            partial.unlink()
            raise RuntimeError(f"Checksum mismatch for {name}")
        partial.replace(target)


def _uv_command() -> list[str]:
    beside_python = Path(sys.executable).parent / ("uv.exe" if sys.platform == "win32" else "uv")
    uv = str(beside_python) if beside_python.exists() else shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv is required for the voice: pip install uv")
    return [uv, "run", "--no-project", "--quiet"]


def _duration(path: Path) -> float:
    with wave.open(str(path)) as audio:
        return audio.getnframes() / audio.getframerate()


def _synthesize(lines: list[dict[str, str]], voice: str, speed: float) -> None:
    """Speak the lines in a few parallel processes; each loads its own model."""
    script = Path(__file__).with_name("synthesize_voice.py")
    processes: list[subprocess.Popen[bytes]] = []
    for index in range(min(_PROCESSES, len(lines))):
        job = config.VOICE_DIR / f"job-{index}.json"
        job.write_text(json.dumps({
            "model": str(config.MODEL_DIR / "kokoro-v1.0.onnx"),
            "voices": str(config.MODEL_DIR / "voices-v1.0.bin"),
            "voice": voice,
            "speed": speed,
            "lines": lines[index::_PROCESSES],
        }), encoding="utf-8")
        processes.append(subprocess.Popen([*_uv_command(), str(script), str(job)]))
    if any([process.wait() for process in processes]):
        raise RuntimeError("Voice synthesis failed")


def build_voices(voices: dict[str, str], speed: float) -> None:
    """Synthesize missing lines for every track and write the manifest.

    All tracks share one picture, so a line lasts as long as its slowest voice.
    """
    tracks = {track: _build_track(voice, speed) for track, voice in voices.items()}
    manifest = {
        key: {
            "files": {track: str(files[key]) for track, files in tracks.items()},
            "duration": max(_duration(files[key]) for files in tracks.values()),
        }
        for key in narration_lines()
    }
    config.VOICE_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _build_track(voice: str, speed: float) -> dict[str, Path]:
    config.VOICE_DIR.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    missing: list[dict[str, str]] = []
    for key, caption in narration_lines().items():
        text = spoken(caption)
        digest = hashlib.sha256(f"{voice}|{speed}|{text}".encode()).hexdigest()[:12]
        files[key] = config.VOICE_DIR / f"{key}-{digest}.wav"
        if not files[key].exists():
            missing.append({"text": text, "file": str(files[key])})
    if missing:
        _ensure_models()
        _synthesize(missing, voice, speed)
    total = sum(_duration(path) for path in files.values())
    print(f"Voice ready: {len(files)} lines, {total:.0f} s ({voice})")
    return files
