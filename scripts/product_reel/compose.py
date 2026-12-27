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
    QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPolygonF,
)

from product_reel import config
from product_reel.narration import lines

WIDTH, HEIGHT = config.VIDEO_SIZE
CAPTION_HEIGHT = 72  # strip for the spoken line; nothing else is ever drawn there
CAPTION_FONT = 38
CONTENT = QRectF(0, 0, WIDTH, HEIGHT - CAPTION_HEIGHT)
_FRAME_WIDTH = CONTENT.height() * config.WINDOW_SIZE[0] / config.WINDOW_SIZE[1]
FRAME = QRectF((WIDTH - _FRAME_WIDTH) / 2, 0, _FRAME_WIDTH, CONTENT.height())  # the app window
ACCENT = QColor("#90caf9")
BACKGROUND = QColor("#0b0d12")
CAMERA_SECONDS = 1.0
DISSOLVE_SECONDS = 0.45
CARD_FADE = 0.8
KEYS_SECONDS = 1.9
CHAPTER_SECONDS = 4.0
HIGHLIGHT = QColor("#ffb74d")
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

    def frame(self, t: float) -> str:
        index = bisect.bisect_right(self.frame_times, t) - 1
        return self.data["frames"][max(0, index)][1]

    def dissolve(self, t: float) -> tuple[str, float] | None:
        """The frame before a cut and how visible it still is."""
        for event in self.data["cut"]:
            if event["t"] <= t < event["t"] + DISSOLVE_SECONDS:
                before = bisect.bisect_left(self.frame_times, event["t"]) - 1
                return self.data["frames"][max(0, before)][1], 1 - _ease((t - event["t"]) / DISSOLVE_SECONDS)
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

    def card(self, t: float) -> tuple[dict[str, Any], float, float] | None:
        """Active title card: content, opacity and seconds since it appeared."""
        for event in self.data["card"]:
            end = event["t"] + event["seconds"]
            if event["t"] <= t < end:
                first = event["t"] == 0
                last = end >= self.duration - 0.05
                rise = 1.0 if first else _ease((t - event["t"]) / CARD_FADE)
                fall = 1.0 if last else _ease((end - t) / CARD_FADE)
                return event, min(rise, fall), t - event["t"]
        return None


class Painter:
    def __init__(self, timeline: Timeline) -> None:
        self.timeline = timeline
        self.scale = 1.0
        self._lines = lines()
        self._images: dict[str, QImage] = {}
        self._last: tuple[tuple[Any, ...], QImage] | None = None
        self._photos = {
            "intro": self._photo("Night Sky", "018"),
            "outro": self._photo("Castles", "001"),
        }
        if config.PRODUCTION == "training":
            self._photos["wildlife"] = self._photo("Wildlife", "014")
            self._photos["castle"] = self._photo("Castles", "12")
        self._logo = QImage(str(config.ROOT / "assets" / "brand02.png")).scaled(
            620, 620, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)

    @staticmethod
    def _photo(album: str, prefix: str) -> QImage:
        path = next((config.PHOTOS / album).glob(f"{prefix}*.jpg"))
        return QImage(str(path)).scaledToWidth(
            2900, Qt.TransformationMode.SmoothTransformation)

    def _load(self, number: str) -> QImage:
        if number not in self._images:
            while len(self._images) >= 3:
                self._images.pop(next(iter(self._images)))
            image = QImage(str(config.CAPTURE_DIR / number))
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
        state = self._still_state(t)
        if state is not None and self._last is not None and self._last[0] == state:
            return self._last[1]
        canvas = self._paint(t)
        self._last = None if state is None else (state, canvas)
        return canvas

    def _still_state(self, t: float) -> tuple[Any, ...] | None:
        """What the picture depends on, or None while something is animated."""
        data = self.timeline.data
        chapter = self.timeline.current("chapter", t)
        if (self.timeline.card(t) or self.timeline.dissolve(t)
                or (chapter and t - chapter["t"] < CHAPTER_SECONDS)
                or any(0 <= t - event["t"] < 0.6 for event in data["click"])
                or any(0 <= t - event["t"] < event["seconds"] for event in data["frame"])
                or any(0 <= t - event["t"] < KEYS_SECONDS for event in data["keys"])):
            return None
        spoken = ""
        for event in data["voice"]:
            age, left = t - event["t"], event["t"] + event["duration"] + 0.25 - t
            if age >= 0 and left > 0:
                if age < 0.3 or left < 0.3:
                    return None
                spoken = event["line"]
        return (self.timeline.frame(t), self.timeline.view(t).getRect(), self.timeline.cursor(t),
                spoken)

    def _paint(self, t: float) -> QImage:
        canvas = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
        canvas.fill(BACKGROUND)
        painter = QPainter(canvas)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform
                               | QPainter.RenderHint.TextAntialiasing)
        painter.setClipRect(CONTENT)
        card = self.timeline.card(t)
        if card is None or card[1] < 1:
            self._window(painter, t)
            self._chapter(painter, t)
        if card is not None:
            self._card(painter, *card)
        self._keys(painter, t)
        painter.setClipping(False)
        self._caption(painter, t)
        painter.end()
        return canvas

    def _window(self, painter: QPainter, t: float) -> None:
        view = self.timeline.view(t)
        painter.save()
        painter.setClipRect(FRAME)
        self._draw_capture(painter, self.timeline.frame(t), view)
        dissolve = self.timeline.dissolve(t)
        if dissolve is not None:
            painter.setOpacity(dissolve[1])
            self._draw_capture(painter, dissolve[0], view)
            painter.setOpacity(1)
        self._frames(painter, t, view)
        self._clicks(painter, t, view)
        self._pointer(painter, self._to_canvas(self.timeline.cursor(t), view))
        painter.restore()

    def _draw_capture(self, painter: QPainter, number: str, view: QRectF) -> None:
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

    def _frames(self, painter: QPainter, t: float, view: QRectF) -> None:
        for event in self.timeline.data["frame"]:
            age = t - event["t"]
            if 0 <= age < event["seconds"]:
                opacity = min(_ease(age / 0.3), _ease((event["seconds"] - age) / 0.3))
                corner = self._to_canvas((event["x"], event["y"]), view)
                far = self._to_canvas((event["x"] + event["w"], event["y"] + event["h"]), view)
                painter.setOpacity(opacity)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for color, width in ((QColor(0, 0, 0, 110), 9), (HIGHLIGHT, 5)):
                    painter.setPen(QPen(color, width))
                    painter.drawRoundedRect(QRectF(corner, far), 12, 12)
                painter.setOpacity(1)

    def _keys(self, painter: QPainter, t: float) -> None:
        """Show a pressed keyboard shortcut above the lower edge of the window."""
        event = self.timeline.current("keys", t)
        if event is None or t - event["t"] >= KEYS_SECONDS:
            return
        age = t - event["t"]
        painter.setOpacity(min(_ease(age / 0.2), _ease((KEYS_SECONDS - age) / 0.3)))
        painter.setFont(self._font(44, QFont.Weight.DemiBold))
        width = painter.fontMetrics().horizontalAdvance(event["text"]) + 90
        area = QRectF((WIDTH - width) / 2, FRAME.bottom() - 170, width, 92)
        painter.setPen(QPen(HIGHLIGHT, 3))
        painter.setBrush(QColor(14, 18, 26, 235))
        painter.drawRoundedRect(area, 20, 20)
        painter.setPen(QColor("white"))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, event["text"])
        painter.setOpacity(1)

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
        """Name a new chapter for a few seconds in the lower left corner."""
        event = self.timeline.current("chapter", t)
        if event is None or not event["title"] or t - event["t"] >= CHAPTER_SECONDS:
            return
        age = t - event["t"]
        shown = _ease(age / 0.5)
        title, kicker = self._font(40, QFont.Weight.DemiBold), self._font(24, QFont.Weight.DemiBold)
        painter.setFont(title)
        width = painter.fontMetrics().horizontalAdvance(event["title"]) + 84
        height = 118 if event.get("kicker") else 88
        area = QRectF(FRAME.x() - 8 + 32 * shown, FRAME.bottom() - 32 - height, width, height)
        painter.setOpacity(min(shown, _ease((CHAPTER_SECONDS - age) / 0.5)))
        painter.setPen(QPen(QColor(255, 255, 255, 45), 2))
        painter.setBrush(QColor(14, 18, 26, 235))
        painter.drawRoundedRect(area, 18, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(QRectF(area.x() + 24, area.y() + 22, 6, height - 44), 3, 3)
        text = area.adjusted(48, 0, 0, 0)
        painter.setPen(ACCENT)
        if event.get("kicker"):
            painter.drawText(text.translated(0, 18), Qt.AlignmentFlag.AlignVCenter, event["title"])
            painter.setPen(QColor(255, 255, 255, 170))
            painter.setFont(kicker)
            painter.drawText(text.translated(0, -28), Qt.AlignmentFlag.AlignVCenter,
                             event["kicker"])
        else:
            painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, event["title"])
        painter.setOpacity(1)

    def _caption(self, painter: QPainter, t: float) -> None:
        for event in self.timeline.data["voice"]:
            start, end = event["t"], event["t"] + event["duration"] + 0.25
            if start <= t < end:
                painter.setOpacity(min(_ease((t - start) / 0.25), _ease((end - t) / 0.25)))
                painter.setPen(QColor(245, 247, 250))
                painter.setFont(self._font(CAPTION_FONT))
                painter.drawText(QRectF(0, CONTENT.bottom(), WIDTH, CAPTION_HEIGHT),
                                 Qt.AlignmentFlag.AlignCenter, self._lines[event["line"]])
                painter.setOpacity(1)
                return

    def _card(
        self, painter: QPainter, event: dict[str, Any], opacity: float, age: float
    ) -> None:
        name: str = event["name"]
        painter.setOpacity(opacity)
        photo = self._photos[event.get("photo", name)]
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

        if name == "lesson":
            white = QColor("white")
            text(330, 40, event["kicker"], 0.1, HIGHLIGHT, QFont.Weight.DemiBold)
            text(410, 104, event["title"], 0.2, white, QFont.Weight.Bold)
            for row, point in enumerate(event["points"]):
                text(640 + 76 * row, 42, point, 0.6 + 0.25 * row, QColor(225, 232, 242))
            painter.setOpacity(1)
            return

        # In the intro the name appears as the voice introduces it.
        training = config.PRODUCTION == "training"
        voice = {spoken["line"]: spoken["t"] for spoken in self.timeline.data["voice"]}
        reveal = 0.1 if training or name != "intro" else voice["intro_2"]
        painter.setOpacity(opacity * _ease((age - reveal) / 0.9))
        painter.drawImage(QPointF((WIDTH - self._logo.width()) / 2, 150), self._logo)
        white = QColor("white")
        text(800, 132, "DonkeyLens", reveal + 0.2, white, QFont.Weight.Bold)
        if training:
            text(748, 38, "T R A I N I N G   V I D E O", reveal + 0.1, HIGHLIGHT,
                 QFont.Weight.Bold)
        if name == "intro":
            text(1000, 46, "The complete guide, step by step" if training
                 else "Find any photo. Keep it private.", reveal + 0.7, ACCENT)
        else:
            text(990, 46, "Windows  \u00b7  macOS  \u00b7  Linux", 0.8, ACCENT)
            text(1075, 40, "github.com/baddonkey/donkeylens", 1.3, white)
            for row, credit in enumerate(_CREDITS):
                text(1172 + 40 * row, 26, credit, 1.8, QColor(255, 255, 255, 205))
        painter.setOpacity(1)


def _parts() -> list[str]:
    if config.PRODUCTION == "training":
        from product_reel.training_narration import LESSONS

        return [lesson.key for lesson in LESSONS]
    return ["all"]


def _load_timeline() -> Timeline:
    """Join the recorded parts into one timeline."""
    joined: dict[str, Any] = {"duration": 0.0}
    for part in _parts():
        path = config.CAPTURE_DIR / part / "timeline.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        start: float = joined["duration"]
        for kind, value in data.items():
            if kind == "duration":
                continue
            if kind == "window":
                joined[kind] = value
            elif kind == "frames":
                joined.setdefault(kind, []).extend(
                    [t + start, f"{part}/{number:05d}.jpg"] for t, number in value)
            else:
                joined.setdefault(kind, []).extend(
                    {**event, "t": event["t"] + start} for event in value)
        joined["duration"] = start + data["duration"]
    return Timeline(joined)


def _render_part(job: tuple[int, int, str, str]) -> str:
    first, last, output, production = job
    config.use(production)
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
        picture = painter.render(number / config.FPS)  # keep it alive while its bytes are written
        encoder.stdin.write(picture.constBits())
    encoder.stdin.close()
    if encoder.wait() != 0:
        raise RuntimeError(f"Encoding {output} failed")
    del app
    return output


def _write_voice(timeline: Timeline, track_name: str, output: Path) -> None:
    manifest = json.loads(config.VOICE_MANIFEST.read_text(encoding="utf-8"))
    rate = 24_000
    track = np.zeros(int(timeline.duration * rate) + rate, dtype=np.int32)
    for event in timeline.data["voice"]:
        with wave.open(manifest[event["line"]]["files"][track_name]) as audio:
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


def _chapters(timeline: Timeline) -> list[tuple[float, str]]:
    return [(event["t"], event["title"]) for event in timeline.data["chapter"] if event["title"]]


def _ffmpeg_chapters(timeline: Timeline) -> str:
    """Chapter marks for the video file, so players offer a table of contents."""
    marks = _chapters(timeline)
    if marks and marks[0][0] > 0:
        marks.insert(0, (0.0, "Introduction"))
    ends = [start for start, _ in marks[1:]] + [timeline.duration]
    return ";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(start * 1000)}\nEND={int(end * 1000)}\n"
        f"title={name}\n" for (start, name), end in zip(marks, ends, strict=True))


def _write_contents(timeline: Timeline, output: Path) -> None:
    """Write a table of contents in the form YouTube recognizes."""
    output.with_name(output.stem + "-chapters.txt").write_text("".join(
        f"{int(start // 60):02d}:{int(start % 60):02d} {name}\n"
        for start, name in _chapters(timeline)), encoding="utf-8")


def _export_mp4(video: Path) -> None:
    """Copy the video to MP4 for phones and browsers, with the default voice only.

    With two audio tracks, Windows would start the wrong one in an MP4 file.
    """
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-i", str(video), "-map", "0:v", "-map", "0:a:0",
        "-c", "copy", "-movflags", "+faststart", str(video.with_suffix(".mp4")),
    ], check=True)


def still(t: float, output: Path) -> None:
    """Render one moment, for checking the look."""
    app = QGuiApplication.instance() or QGuiApplication(["compose"])
    Painter(_load_timeline()).render(t).save(str(output))
    del app


def compose(output: Path) -> None:
    timeline = _load_timeline()
    title = ("DonkeyLens Training Video" if config.PRODUCTION == "training"
             else "DonkeyLens product reel")
    total = int(timeline.duration * config.FPS)
    parts = config.WORK / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    # More parts than workers, so quiet and busy stretches even out.
    count = max(_WORKERS * 3, round(timeline.duration / 20))
    edges = [round(total * index / count) for index in range(count + 1)]
    jobs = [(edges[i], edges[i + 1], str(parts / f"{i:03d}.mp4"), config.PRODUCTION) for i in range(count)]
    with multiprocessing.get_context("spawn").Pool(_WORKERS) as pool:
        for done, _part in enumerate(pool.imap(_render_part, jobs), 1):
            print(f"  Composed {done}/{count}", flush=True)
    listing = parts / "parts.txt"
    listing.write_text("".join(f"file '{Path(job[2]).name}'\n" for job in jobs))
    voices = {track: parts / f"voice-{track}.wav" for track in config.VOICES}
    for track, path in voices.items():
        _write_voice(timeline, track, path)
    chapters = parts / "chapters.txt"
    chapters.write_text(_ffmpeg_chapters(timeline), encoding="utf-8")
    _write_contents(timeline, output)
    master = ("highpass=f=65,acompressor=threshold=-22dB:ratio=2:attack=15:release=200,"
              "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000")
    command = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(listing)]
    for path in voices.values():
        command += ["-i", str(path)]
    command += ["-i", str(chapters), "-map", "0:v"]
    for index, track in enumerate(config.VOICES):
        name = f"English ({track} voice)"
        command += ["-map", f"{index + 1}:a", f"-metadata:s:a:{index}", "language=eng",
                    f"-metadata:s:a:{index}", f"title={name}",
                    f"-disposition:a:{index}", "default" if index == 0 else "0"]
    command += [
        "-map_chapters", str(len(voices) + 1), "-c:v", "copy",
        "-af", master, "-c:a", "aac", "-b:a", "192k", "-ac", "2",
        "-t", f"{total / config.FPS:.3f}",
        "-metadata", f"title={title}",
        "-metadata", f"copyright={'. '.join(_CREDITS)}",
        str(output),
    ]
    subprocess.run(command, check=True)
    _export_mp4(output)
