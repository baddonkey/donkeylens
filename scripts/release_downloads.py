"""Download build inputs, retrying only failures that are likely to be temporary."""

from __future__ import annotations

import hashlib
import http.client
import os
import ssl
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar
from urllib.error import HTTPError, URLError

_RETRY_DELAYS = (5.0, 15.0, 45.0)
_TEMPORARY_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_CHUNK_SIZE = 1024 * 1024
_Result = TypeVar("_Result")


def _is_temporary(error: Exception) -> bool:
    if isinstance(error, HTTPError):
        return error.code in _TEMPORARY_STATUS_CODES
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return False
    return isinstance(
        error, (URLError, http.client.HTTPException, ConnectionError, TimeoutError)
    )


def _with_retries(url: str, attempt: Callable[[], _Result]) -> _Result:
    for delay in _RETRY_DELAYS:
        try:
            return attempt()
        except (OSError, http.client.HTTPException) as exc:
            if not _is_temporary(exc):
                raise
            print(f"  Download failed ({exc}); retrying in {delay:.0f} s: {url}", flush=True)
            time.sleep(delay)
    try:
        return attempt()
    except http.client.HTTPException as exc:
        raise ConnectionError(f"incomplete download: {url}") from exc


def fetch_bytes(url: str, *, timeout: int = 60) -> bytes:
    def attempt() -> bytes:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            return response.read()

    return _with_retries(url, attempt)


def download_to_path(url: str, destination: Path, *, timeout: int = 300) -> str:
    """Stream *url* to *destination* and return the SHA-256 digest."""
    destination.parent.mkdir(parents=True, exist_ok=True)

    def attempt() -> str:
        digest = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            with destination.open("wb") as output:
                while chunk := response.read(_CHUNK_SIZE):
                    digest.update(chunk)
                    output.write(chunk)
        return digest.hexdigest()

    return _with_retries(url, attempt)


def warn_not_vendored(path: str, url: str) -> None:
    """Point out a license text that is missing from ``vendor/licenses``."""
    prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") == "true" else "WARNING: "
    print(f"{prefix}vendor/licenses/{path} is missing; downloading {url}", flush=True)
