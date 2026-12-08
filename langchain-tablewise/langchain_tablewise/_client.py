"""Minimal client for the Tablewise API (https://tablewise.dev/docs). Standard library only.

Kept byte-identical in langchain-tablewise and llama-index-readers-tablewise (CI checks it) so
neither package needs a third dependency.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_API_URL = "https://api.tablewise.dev"
MODES = ("fidelity", "fast")
# The hosted API refuses larger uploads (HTTP 413); checking first keeps memory bounded and
# saves the upload. Override with max_bytes for a self-hosted API with a higher limit.
DEFAULT_MAX_BYTES = 25 * 1024 * 1024
_KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{4,200}$")


class TablewiseError(RuntimeError):
    """The API refused or failed the conversion. `code` is the API error code when there is one."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None,
                 detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.detail = detail or {}


@dataclass
class Conversion:
    markdown: str
    engine: str | None = None
    units: int | None = None
    fallback_from: str | None = None
    quality: Any = None
    usage: dict[str, Any] = field(default_factory=dict)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The API key must never follow a redirect to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def resolve_api_key(api_key: str | None) -> str:
    key = (api_key or os.environ.get("TABLEWISE_API_KEY") or "").strip()
    if not key:
        raise TablewiseError(
            "No Tablewise API key. Pass api_key=... or set TABLEWISE_API_KEY. "
            "Free key (50 units/month, no card): https://tablewise.dev")
    if not _KEY_RE.match(key):
        # Never echo the value: it may be a real secret with a stray character.
        raise TablewiseError("The Tablewise API key has an unexpected format (letters, digits, '_' or '-' only).")
    return key


def _redact(value: Any, secret: str) -> Any:
    if isinstance(value, str):
        return value.replace(secret, "[redacted]")
    if isinstance(value, dict):
        return {_redact(k, secret): _redact(v, secret) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v, secret) for v in value]
    return value


def _check_url(api_url: str) -> str:
    parts = urllib.parse.urlsplit(api_url)
    local = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ValueError("api_url must be https (http only for localhost)")
    return api_url.rstrip("/")


def _safe_filename(name: str) -> str:
    cleaned = "".join("_" if ch in '"\\\r\n' or ord(ch) < 32 else ch for ch in Path(name).name)
    return cleaned or "document"


def _multipart(filename: str, data: bytes, mode: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    name = _safe_filename(filename)
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"mode\"\r\n\r\n{mode}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"; "
            f"filename*=UTF-8''{urllib.parse.quote(name, safe='')}\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode("utf-8")
    return head + data + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def read_limited(path: str | os.PathLike[str], max_bytes: int = DEFAULT_MAX_BYTES) -> bytes:
    file = Path(path)
    if not file.is_file():
        raise FileNotFoundError(file)
    with file.open("rb") as fh:  # one open, bounded read: no stat-then-read race
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise TablewiseError(f"{file.name} exceeds {max_bytes} bytes, the API's limit.", code="too_large")
    return data


def convert(path: str | os.PathLike[str] | None = None, *, data: bytes | None = None,
            filename: str | None = None, api_key: str | None = None, mode: str = "fidelity",
            api_url: str = DEFAULT_API_URL, timeout: float = 300.0, max_bytes: int = DEFAULT_MAX_BYTES,
            user_agent: str = "tablewise-python") -> Conversion:
    """Upload one file (a local path, or bytes plus a filename) to POST /v1/convert."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if data is None:
        if path is None:
            raise ValueError("pass a path or data=")
        data = read_limited(path, max_bytes)
        filename = filename or Path(path).name
    elif len(data) > max_bytes:
        raise TablewiseError(f"{filename or 'document'} is {len(data)} bytes; the API accepts up to {max_bytes}.",
                             code="too_large")
    key = resolve_api_key(api_key)
    body, content_type = _multipart(filename or "document", data, mode)
    del data
    req = urllib.request.Request(
        _check_url(api_url) + "/v1/convert", data=body, method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": content_type,
                 "Accept": "application/json", "User-Agent": user_agent})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except ValueError:
        raise TablewiseError("The Tablewise API answered with something that is not JSON.") from None
    except urllib.error.HTTPError as exc:
        detail: dict[str, Any] = {}
        try:
            raw = json.loads(exc.read() or b"{}")
            detail = raw.get("detail", raw) if isinstance(raw, dict) else {}
        except (ValueError, OSError):
            pass
        if not isinstance(detail, dict):
            detail = {"message": str(detail)}
        detail = _redact(detail, key)
        message = str(detail.get("message") or f"HTTP {exc.code}")
        raise TablewiseError(f"Tablewise API error {exc.code}: {message}", status=exc.code,
                             code=detail.get("code"), detail=detail) from None
    except urllib.error.URLError as exc:
        raise TablewiseError(f"Could not reach the Tablewise API: {_redact(str(exc.reason), key)}") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("markdown"), str):
        raise TablewiseError("Unexpected response from the Tablewise API (no 'markdown').")
    return Conversion(markdown=payload["markdown"], engine=payload.get("engine"), units=payload.get("units"),
                      fallback_from=payload.get("fallback_from"), quality=payload.get("quality"),
                      usage=payload.get("usage") or {})


def flat_metadata(name: str, result: Conversion, mode: str) -> dict[str, Any]:
    """Metadata built from the API response, scalar values only (str, int, bool)."""
    meta: dict[str, Any] = {"file_name": name, "tablewise_mode": mode}
    if isinstance(result.engine, str):
        meta["tablewise_engine"] = result.engine
    if isinstance(result.units, int) and not isinstance(result.units, bool):
        meta["tablewise_units"] = result.units
    if isinstance(result.fallback_from, str) and result.fallback_from:
        meta["tablewise_fallback_from"] = result.fallback_from
    quality = result.quality if isinstance(result.quality, dict) else {}
    for src, dst in (("tables", "tables"), ("table_rows", "table_rows")):
        value = quality.get(src)
        if isinstance(value, int) and not isinstance(value, bool):
            meta[dst] = value
    if "review" in quality:
        meta["needs_review"] = bool(quality["review"])
        reasons = quality.get("reasons")
        meta["review_reasons"] = ",".join(str(r) for r in reasons) if isinstance(reasons, list) else ""
    return meta
