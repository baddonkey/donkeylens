"""Turn the recorded frames, events and voice into the finished video."""

from __future__ import annotations

import bisect
import json
import multiprocessing
import os
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF,
)

from product_reel import config
from product_reel.narration import LINES

WIDTH, HEIGHT = config.VIDEO_SIZE
FRAME = QRectF(128, 34, 2304, 1296)  # the application window on the canvas
ACCENT = QColor("#90caf9")
CAMERA_SECONDS = 1.0
DISSOLVE_SECONDS = 0.45
CARD_FADE = 0.8
_WORKERS = max(1, min(6, (os.cpu_count() or 4) - 3))
_CREDITS = (
    "Photos \u00a9 Giles Laurent (gileslaurent.com), CC BY-SA 4.0, via Wikimedia Commons; "
    "cropped, resized and animated",
    "Computer photo: 1904.CC (Manuel Schmalstieg), CC0, via Wikimedia Commons",
    "This video: CC BY-SA 4.0  \u00b7  creativecommons.org/licenses/by-sa/4.0",
)


def _ease(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * value * (value * (6 * value - 15) + 10)


class Timeline:
    """Answers what the viewer sees at a given second."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.duration: float = data["duration"]
        self.frame_times = [entry[0] for entry in data["frames"]]
        self.cursor_times = [event["t"] for event in data["cursor"]]
        self._camera = self._camera_track()

    def _camera_track(self) -> list[tuple[float, tuple[float, ...], tuple[float, ...]]]:
        width, height = self.data["window"]
        track: list[tuple[float, tuple[float, ...], tuple[float, ...]]] = [(-10.0, (width / 2, height / 2, 1.0),
            (width / 2, height / 2, 1.0))]
        for event in self.data["camera"]:
            here = self._blend(track[-1], event["t"])
            track.append((event["t"], here, (event["x"], event["y"], event["zoom"])))
        return track

    @staticmethod
    def _blend(
        move: tuple[float, tuple[float, ...], tuple[float, ...]], t: float
    ) -> tuple[float, ...]:
        amount = _ease((t - move[0]) / CAMERA_SECONDS)
        return tuple(a + (b - a) * amount for a, b in zip(move[1], move[2], strict=True))

    def view(self, t: float) -> QRectF:
        """The visible part of the window, in logical window coordinates."""
        index = bisect.bisect_right(self._camera, t, key=lambda move: move[0]) - 1
        x, y, zoom = self._blend(self._camera[max(0, index)], t)
        width, height = self.data["window"]
        w, h = width / zoom, height / zoom
        return QRectF(min(max(x - w / 2, 0), width - w), min(max(y - h / 2, 0), height - h), w, h)

    def frame(self, t: float) -> int:
        index = bisect.bisect_right(self.frame_times, t) - 1
        return self.data["frames"][max(0, index)][1]

    def dissolve(self, t: float) -> tuple[int, float] | None:
        """The frame before a cut and how visible it still is."""
        for event in self.data["cut"]:
            if event["t"] <= t < event["t"] + DISSOLVE_SECONDS:
                before = bisect.bisect_left(self.frame_times, event["t"]) - 1
                return max(0, before), 1 - _ease((t - event["t"]) / DISSOLVE_SECONDS)
        return None

    def cursor(self, t: float) -> tuple[float, float]:
        events = self.data["cursor"]
        index = bisect.bisect_right(self.cursor_times, t)
        if index == 0:
            return events[0]["x"], events[0]["y"]
        if index == len(events):
            return events[-1]["x"], events[-1]["y"]
        a, b = events[index - 1], events[index]
        amount = (t - a["t"]) / max(1e-6, b["t"] - a["t"])
        return a["x"] + (b["x"] - a["x"]) * amount, a["y"] + (b["y"] - a["y"]) * amount

    def current(self, kind: str, t: float) -> dict[str, Any] | None:
        past = [event for event in self.data[kind] if event["t"] <= t]
        return past[-1] if past else None

    def card(self, t: float) -> tuple[str, float, float] | None:
        """Active title card: name, opacity and seconds since it appeared."""
        for event in self.data["card"]:
            end = event["t"] + event["seconds"]
            if event["t"] <= t < end:
                first = event["t"] == 0
                last = end >= self.duration - 0.05
                rise = 1.0 if first else _ease((t - event["t"]) / CARD_FADE)
                fall = 1.0 if last else _ease((end - t) / CARD_FADE)
                return event["name"], min(rise, fall), t - event["t"]
        return None


class Painter:
    def __init__(self, timeline: Timeline) -> None:
        self.timeline = timeline
        self.scale = 1.0
        self._images: dict[int, QImage] = {}
        self._backdrop = self._make_backdrop()
        self._photos = {
            "intro": self._photo("Night Sky", "018"),
            "outro": self._photo("Castles", "001"),
        }
        self._logo = QImage(str(config.ROOT / "assets" / "brand02.png")).scaled(
            620, 620, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)

    @staticmethod
    def _photo(album: str, prefix: str) -> QImage:
        path = next((config.PHOTOS / album).glob(f"{prefix}*.jpg"))
        return QImage(str(path)).scaledToWidth(
            2900, Qt.TransformationMode.SmoothTransformation)

    @staticmethod
    def _make_backdrop() -> QImage:
        image = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        gradient = QLinearGradient(0, 0, WIDTH, HEIGHT)
        gradient.setColorAt(0, QColor("#1b2433"))
        gradient.setColorAt(0.55, QColor("#10141c"))
        gradient.setColorAt(1, QColor("#0b0d12"))
        painter.fillRect(image.rect(), gradient)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for spread in range(28, 0, -2):  # soft shadow
            painter.setBrush(QColor(0, 0, 0, 10))
            painter.drawRoundedRect(
                FRAME.adjusted(-spread, -spread + 8, spread, spread + 8), 20 + spread, 20 + spread)
        painter.end()
        return image

    def _load(self, number: int) -> QImage:
        if number not in self._images:
            while len(self._images) >= 3:
                self._images.pop(next(iter(self._images)))
            image = QImage(str(config.CAPTURE_DIR / f"{number:05d}.jpg"))
            if image.isNull():
                raise OSError(f"Missing captured frame {number}")
            self._images[number] = image
        return self._images[number]

    @staticmethod
    def _font(size: int, weight: QFont.Weight = QFont.Weight.Medium) -> QFont:
        font = QFont("Avenir Next")
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def render(self, t: float) -> QImage:
        canvas = self._backdrop.copy()
        painter = QPainter(canvas)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform
                               | QPainter.RenderHint.TextAntialiasing)
        card = self.timeline.card(t)
        if card is None or card[1] < 1:
            self._window(painter, t)
            self._chapter(painter, t)
        if card is not None:
            self._card(painter, *card)
        self._caption(painter, t)
        painter.end()
        return canvas

    def _window(self, painter: QPainter, t: float) -> None:
        view = self.timeline.view(t)
        outline = QPainterPath()
        outline.addRoundedRect(FRAME, 18, 18)
        painter.save()
        painter.setClipPath(outline)
        self._draw_capture(painter, self.timeline.frame(t), view)
        dissolve = self.timeline.dissolve(t)
        if dissolve is not None:
            painter.setOpacity(dissolve[1])
            self._draw_capture(painter, dissolve[0], view)
            painter.setOpacity(1)
        self._clicks(painter, t, view)
        self._pointer(painter, self._to_canvas(self.timeline.cursor(t), view))
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 2))
        painter.drawRoundedRect(FRAME, 18, 18)

    def _draw_capture(self, painter: QPainter, number: int, view: QRectF) -> None:
        image = self._load(number)
        ratio = image.width() / self.timeline.data["window"][0]
        painter.drawImage(FRAME, image, QRectF(
            view.x() * ratio, view.y() * ratio, view.width() * ratio, view.height() * ratio))

    @staticmethod
    def _to_canvas(point: tuple[float, float], view: QRectF) -> QPointF:
        zoom = FRAME.width() / view.width()
        return QPointF(FRAME.x() + (point[0] - view.x()) * zoom,
                       FRAME.y() + (point[1] - view.y()) * zoom)

    def _clicks(self, painter: QPainter, t: float, view: QRectF) -> None:
        for event in self.timeline.data["click"]:
            age = (t - event["t"]) / 0.55
            if 0 <= age < 1:
                color = QColor(ACCENT)
                color.setAlphaF(0.75 * (1 - age))
                painter.setPen(QPen(color, 6 * (1 - age) + 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                radius = 12 + 46 * _ease(age)
                painter.drawEllipse(self._to_canvas((event["x"], event["y"]), view), radius, radius)

    @staticmethod
    def _pointer(painter: QPainter, tip: QPointF) -> None:
        shape = [(0, 0), (0, 40), (9.5, 31.5), (15.5, 45), (22, 42), (16, 29), (28, 28.5)]
        polygon = QPolygonF([QPointF(tip.x() + x, tip.y() + y) for x, y in shape])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 70))
        painter.drawPolygon(polygon.translated(3, 4))
        painter.setPen(QPen(QColor("white"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QColor("#111318"))
        painter.drawPolygon(polygon)

    def _chapter(self, painter: QPainter, t: float) -> None:
        event = self.timeline.current("chapter", t)
        if event is None or not event["title"]:
            return
        opacity = _ease((t - event["t"]) / 0.5)
        painter.setOpacity(opacity)
        area = QRectF(FRAME.x() + 22 * opacity, FRAME.bottom(), 420, HEIGHT - FRAME.bottom())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(QRectF(FRAME.x(), area.center().y() - 20, 6, 40), 3, 3)
        painter.setPen(ACCENT)
        painter.setFont(self._font(30, QFont.Weight.DemiBold))
        painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, event["title"])
        painter.setOpacity(1)

    def _caption(self, painter: QPainter, t: float) -> None:
        for event in self.timeline.data["voice"]:
            start, end = event["t"], event["t"] + event["duration"] + 0.25
            if start <= t < end:
                painter.setOpacity(min(_ease((t - start) / 0.25), _ease((end - t) / 0.25)))
                painter.setFont(self._font(33))
                area = QRectF(WIDTH / 2 - 700, FRAME.bottom(), 1560, HEIGHT - FRAME.bottom())
                text = LINES[event["line"]]
                if painter.fontMetrics().horizontalAdvance(text) > area.width():
                    # Break near the middle instead of leaving one word behind.
                    spaces = [i for i, letter in enumerate(text) if letter == " "]
                    middle = min(spaces, key=lambda i: abs(i - len(text) / 2))
                    text = f"{text[:middle]}\n{text[middle + 1:]}"
                flags = Qt.AlignmentFlag.AlignCenter
                painter.setPen(QColor(0, 0, 0, 160))
                painter.drawText(area.translated(0, 2), flags, text)
                painter.setPen(QColor(245, 247, 250))
                painter.drawText(area, flags, text)
                painter.setOpacity(1)
                return

    def _card(self, painter: QPainter, name: str, opacity: float, age: float) -> None:
        painter.setOpacity(opacity)
        photo = self._photos[name]
        grow = 1 + 0.006 * age  # slow drift
        width, height = WIDTH / grow, HEIGHT / grow
        painter.drawImage(QRectF(0, 0, WIDTH, HEIGHT), photo, QRectF(
            (photo.width() - width) / 2, (photo.height() - height) / 2, width, height))
        shade = QLinearGradient(0, 0, 0, HEIGHT)
        shade.setColorAt(0, QColor(6, 9, 15, 150))
        shade.setColorAt(0.6, QColor(6, 9, 15, 165))
        shade.setColorAt(1, QColor(6, 9, 15, 235))
        painter.fillRect(QRectF(0, 0, WIDTH, HEIGHT), shade)

        def text(y: float, size: int, content: str, start: float, color: QColor,
                 weight: QFont.Weight = QFont.Weight.Medium) -> None:
            shown = _ease((age - start) / 0.9)
            painter.setOpacity(opacity * shown)
            painter.setPen(color)
            painter.setFont(self._font(size, weight))
            painter.drawText(QRectF(0, y + 18 * (1 - shown), WIDTH, size * 1.5),
                             Qt.AlignmentFlag.AlignCenter, content)

        # In the intro the name appears as the voice introduces it.
        voice = {event["line"]: event["t"] for event in self.timeline.data["voice"]}
        reveal = voice["intro_2"] if name == "intro" else 0.1
        painter.setOpacity(opacity * _ease((age - reveal) / 0.9))
        painter.drawImage(QPointF((WIDTH - self._logo.width()) / 2, 150), self._logo)
        white = QColor("white")
        text(800, 132, "DonkeyLens", reveal + 0.2, white, QFont.Weight.Bold)
        if name == "intro":
            text(1000, 46, "Find any photo. Keep it private.", reveal + 0.7, ACCENT)
        else:
            text(990, 46, "Windows  \u00b7  macOS  \u00b7  Linux", 0.8, ACCENT)
            text(1075, 40, "github.com/baddonkey/donkeylens", 1.3, white)
            for row, credit in enumerate(_CREDITS):
                text(1172 + 40 * row, 26, credit, 1.8, QColor(255, 255, 255, 205))
        painter.setOpacity(1)


def _load_timeline() -> Timeline:
    return Timeline(json.loads(config.TIMELINE.read_text(encoding="utf-8")))


def _render_part(job: tuple[int, int, str]) -> str:
    first, last, output = job
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QGuiApplication.instance() or QGuiApplication(["compose"])
    painter = Painter(_load_timeline())
    encoder = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra",
        "-s", f"{WIDTH}x{HEIGHT}", "-r", str(config.FPS), "-i", "-",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-threads", "2", output,
    ], stdin=subprocess.PIPE)
    assert encoder.stdin is not None
    for number in range(first, last):
        encoder.stdin.write(painter.render(number / config.FPS).constBits())
    encoder.stdin.close()
    if encoder.wait() != 0:
        raise RuntimeError(f"Encoding {output} failed")
    del app
    return output


def _write_voice(timeline: Timeline, output: Path) -> None:
    manifest = json.loads(config.VOICE_MANIFEST.read_text(encoding="utf-8"))
    rate = 24_000
    track = np.zeros(int(timeline.duration * rate) + rate, dtype=np.int32)
    for event in timeline.data["voice"]:
        with wave.open(manifest[event["line"]]["file"]) as audio:
            if audio.getframerate() != rate or audio.getnchannels() != 1:
                raise RuntimeError("Unexpected voice format")
            samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype=np.int16)
        start = int(event["t"] * rate)
        track[start : start + samples.size] += samples
    with wave.open(str(output), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(np.clip(track, -32768, 32767).astype(np.int16).tobytes())


def still(t: float, output: Path) -> None:
    """Render one moment, for checking the look."""
    app = QGuiApplication.instance() or QGuiApplication(["compose"])
    Painter(_load_timeline()).render(t).save(str(output))
    del app


def compose(output: Path) -> None:
    timeline = _load_timeline()
    total = int(timeline.duration * config.FPS)
    parts = config.WORK / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    # More parts than workers, so quiet and busy stretches even out.
    count = _WORKERS * 3
    edges = [round(total * index / count) for index in range(count + 1)]
    jobs = [(edges[i], edges[i + 1], str(parts / f"{i:02d}.mp4")) for i in range(count)]
    with multiprocessing.get_context("spawn").Pool(_WORKERS) as pool:
        for done, _part in enumerate(pool.imap(_render_part, jobs), 1):
            print(f"  Composed {done}/{count}", flush=True)
    listing = parts / "parts.txt"
    listing.write_text("".join(f"file '{Path(job[2]).name}'\n" for job in jobs))
    voice = parts / "voice.wav"
    _write_voice(timeline, voice)
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(listing), "-i", str(voice),
        "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-af", "highpass=f=65,acompressor=threshold=-22dB:ratio=2:attack=15:release=200,"
               "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000",
        "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-t", f"{total / config.FPS:.3f}",
        "-metadata", "title=DonkeyLens product reel",
        "-metadata", f"copyright={'. '.join(_CREDITS)}",
        "-movflags", "+faststart", str(output),
    ], check=True)
