from __future__ import annotations

from pathlib import Path

import pytest

from scripts import release_windows
from scripts.release_videos import collect_videos


def test_collect_videos_replacement_downloads_only_the_other_video(tmp_path: Path) -> None:
    # Arrange
    new_reel = tmp_path / "new" / "donkeylens-reel.mp4"
    new_reel.parent.mkdir()
    new_reel.write_bytes(b"new")
    calls: list[tuple[str, ...]] = []

    def gh(*args: str) -> None:
        calls.append(args)
        (tmp_path / "donkeylens-training.mp4").write_bytes(b"old")

    # Act
    videos = collect_videos("owner/repo", tmp_path, [new_reel], gh)

    # Assert
    assert videos == [new_reel.resolve(), tmp_path / "donkeylens-training.mp4"]
    assert calls == [(
        "release", "download", "--repo", "owner/repo",
        "--pattern", "donkeylens-training.mp4", "--dir", str(tmp_path),
    )]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("reel.mp4", b"video", "Unexpected video name"),
        ("donkeylens-reel.mp4", b"", "Missing or empty video"),
    ],
)
def test_collect_videos_invalid_replacement_stops_before_download(
    tmp_path: Path, name: str, content: bytes, message: str,
) -> None:
    # Arrange
    video = tmp_path / name
    video.write_bytes(content)

    def gh(*args: str) -> None:
        pytest.fail("must not download")

    # Act / Assert
    with pytest.raises(RuntimeError, match=message):
        collect_videos("owner/repo", tmp_path, [video], gh)


def test_windows_publish_uploads_videos_collected_before_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    steps: list[str] = []
    uploaded: list[str] = []
    dist = tmp_path / "dist"
    dist.mkdir()

    def run(cmd: list[str], *, capture: bool = False) -> str:
        assert cmd[:2] == ["gh", "release"]
        steps.append(cmd[2])
        if cmd[2] == "download":
            for name in ("donkeylens-reel.mp4", "donkeylens-training.mp4"):
                (Path(cmd[cmd.index("--dir") + 1]) / name).write_bytes(b"video")
        else:
            uploaded.extend(Path(value).name for value in cmd if Path(value).is_file())
        return ""

    def build() -> None:
        steps.append("build")
        (dist / "donkeylens-1.0.1-windows.msi").write_bytes(b"msi")

    def bundle(version: str) -> Path:
        path = dist / f"donkeylens-{version}-windows.zip"
        path.write_bytes(b"zip")
        return path

    class NoRelease:
        returncode = 1

    monkeypatch.setattr(release_windows, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(release_windows, "run", run)
    monkeypatch.setattr(release_windows, "ensure_tool", lambda name: None)
    monkeypatch.setattr(release_windows, "ensure_clean_tree", lambda: None)
    monkeypatch.setattr(release_windows, "read_version", lambda: "1.0.1")
    monkeypatch.setattr(release_windows, "current_branch", lambda: "main")
    monkeypatch.setattr(release_windows, "build_windows", build)
    monkeypatch.setattr(release_windows, "create_zip_bundle", bundle)
    monkeypatch.setattr(release_windows, "create_and_push_tag", lambda tag: steps.append("tag"))
    monkeypatch.setattr(release_windows.subprocess, "run", lambda *args, **kwargs: NoRelease())
    monkeypatch.setattr("sys.argv", ["release_windows.py", "1.0.1", "--stage", "publish"])

    # Act
    result = release_windows.main()

    # Assert
    assert result == 0
    assert steps == ["download", "build", "tag", "create"]
    assert uploaded == [
        "donkeylens-1.0.1-windows.msi", "donkeylens-1.0.1-windows.zip",
        "donkeylens-reel.mp4", "donkeylens-training.mp4",
    ]
