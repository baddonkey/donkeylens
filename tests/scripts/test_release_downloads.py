from __future__ import annotations

import hashlib
import http.client
import io
import ssl
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from scripts import release_downloads

_URL = "https://example.invalid/file"


def _http_error(code: int) -> HTTPError:
    return HTTPError(_URL, code, "error", None, None)  # type: ignore[arg-type]


@pytest.fixture
def delays(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr(release_downloads.time, "sleep", recorded.append)
    return recorded


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def install(*outcomes: Exception | io.BytesIO) -> None:
        remaining = list(outcomes)

        def urlopen(_url: str, *, timeout: int) -> io.BytesIO:
            outcome = remaining.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(release_downloads.urllib.request, "urlopen", urlopen)

    return install


class _Interrupted(io.BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        if self.tell():
            raise http.client.IncompleteRead(b"")
        return super().read(3)


@pytest.mark.parametrize(
    "error",
    [_http_error(503), _http_error(429), URLError(TimeoutError()), ConnectionResetError()],
)
def test_fetch_bytes_temporary_error_retries_and_returns_data(
    serve: Callable[..., None], delays: list[float], error: Exception
) -> None:
    serve(error, io.BytesIO(b"data"))

    assert release_downloads.fetch_bytes(_URL) == b"data"
    assert delays == [release_downloads._RETRY_DELAYS[0]]


@pytest.mark.parametrize(
    "error", [_http_error(404), URLError(ssl.SSLCertVerificationError())]
)
def test_fetch_bytes_permanent_error_fails_immediately(
    serve: Callable[..., None], delays: list[float], error: Exception
) -> None:
    serve(error)

    with pytest.raises(type(error)):
        release_downloads.fetch_bytes(_URL)
    assert delays == []


def test_fetch_bytes_persistent_error_gives_up_after_all_retries(
    serve: Callable[..., None], delays: list[float]
) -> None:
    attempts = len(release_downloads._RETRY_DELAYS) + 1
    serve(*[_http_error(503) for _ in range(attempts)])

    with pytest.raises(HTTPError):
        release_downloads.fetch_bytes(_URL)
    assert delays == list(release_downloads._RETRY_DELAYS)


def test_download_to_path_interrupted_transfer_restarts_file_and_digest(
    tmp_path: Path, serve: Callable[..., None], delays: list[float]
) -> None:
    serve(_Interrupted(b"complete"), io.BytesIO(b"complete"))
    destination = tmp_path / "nested" / "file"

    digest = release_downloads.download_to_path(_URL, destination)

    assert destination.read_bytes() == b"complete"
    assert digest == hashlib.sha256(b"complete").hexdigest()
    assert len(delays) == 1
