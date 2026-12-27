#!/usr/bin/env python3
"""Create the DonkeyLens training video: every feature, lesson by lesson.

Usage (from the project root, with the venv active):
    python scripts/create_training_video.py                       # everything
    python scripts/create_training_video.py --rehearse            # act it out, film nothing
    python scripts/create_training_video.py --lessons sets,export # refilm some lessons
    python scripts/create_training_video.py --compose-only        # same recordings, new look
    python scripts/create_training_video.py --list                # show the lesson names

The result is build/training-video/donkeylens-training.mkv, with a female
(default) and a male audio track. Beside it are an MP4 copy for phones and
browsers, with the female voice only, and a table of contents as a text file.
Every run rebuilds the separate
"training-demo" database and its photo library from tests/sample-data.

It shares its tools with the product reel. Edit the spoken text in
product_reel/training_narration.py and the actions in
product_reel/training_story.py. Requires ffmpeg, exiftool and uv. The app window
appears while recording, for as long as the video lasts; leave it alone.
"""

from __future__ import annotations

import argparse
import shutil
import time

from product_reel import config

config.use("training")

from product_reel import library, voice  # noqa: E402
from product_reel.training_narration import LESSONS  # noqa: E402


def _record(film: set[str]) -> None:
    """Act out the lessons in order, and film those named in *film*.

    Each lesson builds on what the earlier ones did, so lessons before the
    last filmed one are still acted out, quickly and off camera.
    """
    from product_reel.stage import Stage
    from product_reel.training_story import perform

    library.build_library()
    library.reset_database()
    library.compile_translations()
    remaining = set(film)
    stage = Stage()
    try:
        for lesson in LESSONS:
            started = time.perf_counter()
            stage.roll(lesson.key, film=lesson.key in film)
            perform(stage, lesson)
            seconds = stage.recorder.clock
            stage.cut()
            print(f"  {lesson.key}: {time.perf_counter() - started:.0f} s "
                  f"(filmed {seconds:.0f} s)", flush=True)
            remaining.discard(lesson.key)
            if film and not remaining:
                break
    finally:
        stage.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--female-voice", default=config.VOICES["female"],
                        help="Kokoro voice of the default audio track (default %(default)s)")
    parser.add_argument("--male-voice", default=config.VOICES["male"],
                        help="Kokoro voice of the second audio track (default %(default)s)")
    parser.add_argument("--speed", type=float, default=config.VOICE_SPEED)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rehearse", action="store_true", help="act out the lessons, film nothing")
    mode.add_argument("--lessons", help="film only these lessons (comma-separated)")
    mode.add_argument("--compose-only", action="store_true", help="reuse the recordings")
    mode.add_argument("--list", action="store_true", help="list the lessons and stop")
    options = parser.parse_args()
    keys = [lesson.key for lesson in LESSONS]
    if options.list:
        for lesson in LESSONS:
            print(f"{lesson.key:12} {lesson.title}")
        return
    wanted = set(options.lessons.split(",")) if options.lessons else set(keys)
    if unknown := wanted - set(keys):
        parser.error(f"Unknown lessons: {', '.join(sorted(unknown))}")
    missing = [tool for tool in ("ffmpeg", "exiftool") if shutil.which(tool) is None]
    if missing:
        parser.error(f"Please install {' and '.join(missing)} first")

    if not options.compose_only:
        voice.build_voices(
            {"female": options.female_voice, "male": options.male_voice}, options.speed)
        _record(set() if options.rehearse else wanted)
    if options.rehearse:
        return
    from product_reel.compose import compose

    compose(config.OUTPUT)
    for video in (config.OUTPUT, config.OUTPUT.with_suffix(".mp4")):
        print(f"Created {video.relative_to(config.ROOT)} ({video.stat().st_size / 1e6:.0f} MB)")
    print(f"Explore the demo data: donkeylens --db {config.DB_NAME}  "
          "(passphrase: see DB_PASSPHRASE in scripts/product_reel/config.py)")


if __name__ == "__main__":
    main()
