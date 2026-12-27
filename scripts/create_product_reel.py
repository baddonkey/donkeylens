#!/usr/bin/env python3
"""Create the narrated DonkeyLens product reel from the real application.

Usage (from the project root, with the venv active):
    python scripts/create_product_reel.py                 # everything
    python scripts/create_product_reel.py --rehearse      # run the story, film nothing
    python scripts/create_product_reel.py --compose-only  # new look, same recording
    python scripts/create_product_reel.py --female-voice af_heart

The result is build/product-reel/donkeylens-reel.mkv, with a female (default)
and a male audio track. Beside it are an MP4 copy for phones and browsers, with
the female voice only, and a table of contents as a text file. The run rebuilds the
separate "reel-demo" database and its photo library from tests/sample-data, and
leaves both in place to explore with:  donkeylens --db reel-demo

Edit the spoken text in product_reel/narration.py and the actions in
product_reel/story.py. Requires ffmpeg, exiftool and uv; the first run downloads
the voice model (350 MB), and the AI search model if it is not cached yet.
The app window appears while recording; leave it alone until it closes.
"""

from __future__ import annotations

import argparse
import shutil
import time

from product_reel import config, library, voice


def _record(rehearse: bool) -> None:
    from product_reel.stage import Stage
    from product_reel.story import SCENES

    library.build_library()
    library.reset_database()
    library.compile_translations()
    stage = Stage(rehearse=rehearse)
    try:
        stage.roll()
        for scene in SCENES:
            started = time.perf_counter()
            scene(stage)
            print(f"  {scene.__name__}: {time.perf_counter() - started:.0f} s "
                  f"(video at {stage.recorder.clock:.1f} s)", flush=True)
        stage.cut()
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
    mode.add_argument("--rehearse", action="store_true", help="run the story without filming")
    mode.add_argument("--compose-only", action="store_true", help="reuse the last recording")
    options = parser.parse_args()
    missing = [tool for tool in ("ffmpeg", "exiftool") if shutil.which(tool) is None]
    if missing:
        parser.error(f"Please install {' and '.join(missing)} first")

    if not options.compose_only:
        voice.build_voices(
            {"female": options.female_voice, "male": options.male_voice}, options.speed)
        _record(options.rehearse)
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
