from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from donkeylens.utils.thumb_cache import thumb_cache_name_from_stamp
from donkeylens.utils.thumb_crypto import ThumbCrypto

from donkeylens.utils.preview_cache import (
    CachedPreviewReader,
    clear_cached_previews_for,
    count_cached_previews,
    encode_preview,
    expected_preview_filenames,
    list_existing_previews,
    preview_cache_name_from_stamp,
    preview_cache_path,
    preview_dir,
    write_preview,
)


def test_preview_dir_appends_previews_subdir(tmp_path: Path) -> None:
    assert preview_dir(tmp_path) == tmp_path / "previews"


def test_preview_cache_name_is_deterministic_for_same_stamp() -> None:
    a = preview_cache_name_from_stamp("/x/y.jpg", 1234.5, 1024)
    b = preview_cache_name_from_stamp("/x/y.jpg", 1234.5, 1024)
    assert a == b
    assert a.endswith(".jpg")
    # SHA-1 hex (40) + ".jpg"
    assert len(a) == 44


def test_preview_cache_name_changes_when_mtime_changes() -> None:
    a = preview_cache_name_from_stamp("/x/y.jpg", 100.0, 1024)
    b = preview_cache_name_from_stamp("/x/y.jpg", 200.0, 1024)
    assert a != b


def test_preview_cache_name_changes_when_size_changes() -> None:
    a = preview_cache_name_from_stamp("/x/y.jpg", 100.0, 1024)
    b = preview_cache_name_from_stamp("/x/y.jpg", 100.0, 2048)
    assert a != b


def test_preview_cache_path_lives_under_previews_subdir(tmp_path: Path) -> None:
    src = tmp_path / "img.jpg"
    Image.new("RGB", (4, 4), "red").save(src)
    out = preview_cache_path(str(src), tmp_path)
    assert out.parent == tmp_path / "previews"
    assert out.suffix == ".jpg"


def _seed_previews(
    tmp_path: Path,
    stamps: dict[str, tuple[float, int]],
    *,
    encrypted: bool,
) -> None:
    pdir = preview_dir(tmp_path)
    pdir.mkdir(parents=True, exist_ok=True)
    suffix = ".jpg.enc" if encrypted else ".jpg"
    for name in expected_preview_filenames(stamps, encrypted=encrypted):
        # Filename already carries the right suffix.
        assert name.endswith(suffix)
        (pdir / name).write_bytes(b"x")


def test_count_cached_previews_counts_only_matching_files(tmp_path: Path) -> None:
    stamps = {
        "/a.jpg": (1.0, 100),
        "/b.jpg": (2.0, 200),
        "/c.jpg": (3.0, 300),
    }
    # Only seed two of three.
    partial = {k: stamps[k] for k in ("/a.jpg", "/b.jpg")}
    _seed_previews(tmp_path, partial, encrypted=False)

    assert count_cached_previews(tmp_path, stamps, encrypted=False) == 2
    assert count_cached_previews(tmp_path, partial, encrypted=False) == 2
    assert count_cached_previews(tmp_path, {}, encrypted=False) == 0


def test_count_cached_previews_respects_encryption_flag(tmp_path: Path) -> None:
    stamps = {"/a.jpg": (1.0, 100)}
    _seed_previews(tmp_path, stamps, encrypted=True)
    # Plain .jpg lookup ignores .jpg.enc files.
    assert count_cached_previews(tmp_path, stamps, encrypted=False) == 0
    assert count_cached_previews(tmp_path, stamps, encrypted=True) == 1


def test_clear_cached_previews_removes_only_listed_stamps(tmp_path: Path) -> None:
    folder_a = {"/a1.jpg": (1.0, 100), "/a2.jpg": (2.0, 200)}
    folder_b = {"/b1.jpg": (3.0, 300)}
    _seed_previews(tmp_path, folder_a, encrypted=False)
    _seed_previews(tmp_path, folder_b, encrypted=False)

    removed = clear_cached_previews_for(tmp_path, folder_a, encrypted=False)
    assert removed == 2

    remaining = list_existing_previews(tmp_path, encrypted=False)
    assert remaining == expected_preview_filenames(folder_b, encrypted=False)


def test_clear_cached_previews_tolerates_missing_files(tmp_path: Path) -> None:
    stamps = {"/x.jpg": (1.0, 100)}
    # Nothing seeded — must not raise and should report zero removals.
    assert clear_cached_previews_for(tmp_path, stamps, encrypted=False) == 0


def test_cached_preview_reader_encrypted_preview_returns_decoded_image(tmp_path: Path) -> None:
    # Arrange
    name = preview_cache_name_from_stamp("/x/y.jpg", 100.0, 1024)
    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), "red").save(buffer, "JPEG")
    preview_dir(tmp_path).mkdir()
    encrypted = ThumbCrypto("secret", tmp_path).encrypt(buffer.getvalue())
    (preview_dir(tmp_path) / (name[:-4] + ".jpg.enc")).write_bytes(encrypted)
    reader = CachedPreviewReader(tmp_path, "secret")

    # Act
    image = reader.load("/x/y.jpg", 100.0, 1024)
    other_stamp = reader.load("/x/y.jpg", 200.0, 1024)
    wrong_key = CachedPreviewReader(tmp_path, "other").load("/x/y.jpg", 100.0, 1024)

    # Assert
    assert image is not None and image.size == (400, 300)
    assert other_stamp is None and wrong_key is None
    image.close()


@pytest.mark.parametrize("key", ["", "secret"])
def test_cached_thumbnail_reader_decodes_matching_stamp_and_rejects_unusable_cache(
    tmp_path: Path, key: str,
) -> None:
    # Arrange
    name = thumb_cache_name_from_stamp("/x/y.jpg", 100.0, 1024)
    buffer = io.BytesIO()
    Image.new("RGB", (144, 108), "red").save(buffer, "PNG")
    data = buffer.getvalue()
    if key:
        data = ThumbCrypto(key, tmp_path).encrypt(data)
    target = tmp_path / (name[:-4] + ".enc" if key else name)
    target.write_bytes(data)
    reader = CachedPreviewReader(tmp_path, key)

    # Act
    image = reader.load_thumb("/x/y.jpg", 100.0, 1024)
    other_stamp = reader.load_thumb("/x/y.jpg", 200.0, 1024)
    wrong_key = CachedPreviewReader(tmp_path, "wrong").load_thumb("/x/y.jpg", 100.0, 1024)
    target.write_bytes(b"corrupt")
    corrupt = reader.load_thumb("/x/y.jpg", 100.0, 1024)

    # Assert
    assert image is not None and image.size == (144, 108)
    assert other_stamp is None and wrong_key is None and corrupt is None
    image.close()


def test_encode_preview_transparent_image_keeps_alpha() -> None:
    # Arrange
    source = Image.new("RGBA", (16, 16), (200, 100, 50, 0))
    source.paste((200, 100, 50, 255), (8, 0, 16, 16))

    # Act
    with Image.open(io.BytesIO(encode_preview(source))) as result:
        alpha = result.convert("RGBA").getchannel("A")

    # Assert
    assert (alpha.getpixel((0, 8)), alpha.getpixel((15, 8))) == (0, 255)


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P"])
def test_encode_preview_opaque_image_is_jpeg(mode: str) -> None:
    # Arrange
    source = Image.new("RGB", (16, 16), "red").convert(mode)

    # Act
    with Image.open(io.BytesIO(encode_preview(source))) as result:
        image_format = result.format

    # Assert
    assert image_format == "JPEG"


@pytest.mark.parametrize("key", ["", "secret"])
def test_write_preview_transparent_image_roundtrips_through_reader(
    tmp_path: Path, key: str
) -> None:
    # Arrange
    name = preview_cache_name_from_stamp("/x/y.png", 100.0, 1024)
    target = preview_dir(tmp_path) / name
    marker = target.with_name(name + (".enc.skip" if key else ".skip"))
    marker.parent.mkdir(parents=True)
    marker.write_text("timeout", encoding="utf-8")

    # Act
    write_preview(
        encode_preview(Image.new("RGBA", (40, 30), (255, 0, 0, 0))),
        target,
        ThumbCrypto(key, tmp_path),
    )
    image = CachedPreviewReader(tmp_path, key).load("/x/y.png", 100.0, 1024)

    # Assert
    assert image is not None and image.size == (40, 30)
    assert image.convert("RGBA").getchannel("A").getextrema() == (0, 0)
    assert len(list(preview_dir(tmp_path).iterdir())) == 1  # no marker or temp file


def test_write_preview_failed_replace_keeps_existing_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    target = tmp_path / "preview.jpg"
    target.write_bytes(b"old")

    def fail(_source: object, _target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("donkeylens.utils.preview_cache.os.replace", fail)

    # Act
    with pytest.raises(OSError, match="disk full"):
        write_preview(b"new", target, ThumbCrypto("", tmp_path))

    # Assert
    assert target.read_bytes() == b"old"
    assert not list(tmp_path.glob("*.tmp"))
