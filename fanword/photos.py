"""Search free-licensed photos (Openverse + Wikimedia Commons) and download them.

Both services are queried anonymously with plain ``urllib`` so photo search
works without any extra API key or dependency.  Openverse (CC-licensed images
from many sources) is tried first; Wikimedia Commons is used when Openverse is
unreachable, rate-limited or has no matches.
"""

from __future__ import annotations

import base64
import html as _html
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

OPENVERSE_ENDPOINT = "https://api.openverse.org/v1/images/"
WIKIMEDIA_ENDPOINT = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "FanWord/1.0 (GTK word processor; photo search)"
MAX_IMAGE_BYTES = 30 * 1024 * 1024
DEFAULT_PAGE_SIZE = 24


class PhotoSearchError(Exception):
    """A user-presentable error raised by photo search or download."""


@dataclass
class PhotoResult:
    title: str
    creator: str
    license: str
    license_url: str
    source: str
    page_url: str
    image_url: str
    thumbnail_url: str
    width: int = 0
    height: int = 0

    def credit_line(self) -> str:
        """A short, readable attribution caption for the document."""
        title = _clean_text(self.title) or "Untitled"
        creator = _clean_text(self.creator) or "Unknown creator"
        license_label = _clean_text(self.license)
        source = _clean_text(self.source) or "photo source"
        parts = [f"Photo: \u201c{_truncate(title, 90)}\u201d by {_truncate(creator, 70)}"]
        if license_label:
            parts.append(license_label)
        parts.append(source)
        return " \u00b7 ".join(parts)


def _clean_text(value) -> str:
    text = _html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "\u2026"


def _to_int(value) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def _license_label(code: str, version: str = "") -> str:
    code = (code or "").strip().lower()
    version = (version or "").strip()
    if not code:
        return ""
    if code in ("cc0", "zero"):
        return "CC0"
    if code in ("pdm", "publicdomain", "public domain"):
        return "Public Domain"
    if code in ("by", "by-sa", "by-nc", "by-nc-sa", "by-nd", "by-nc-nd"):
        label = "CC " + code.upper()
        return f"{label} {version}".strip()
    return code.upper()


def _opener_for(url: str):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def _error_detail(body: bytes) -> str:
    text = body.decode("utf-8", "replace").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error.get("status") or "")[:200]
            if isinstance(error, str):
                return error[:200]
    except ValueError:
        pass
    return re.sub(r"\s+", " ", text)[:160]


def _get_json(url: str, params: dict, timeout: int, cancel_event=None):
    query = urllib.parse.urlencode(params)
    full = f"{url}?{query}" if query else url
    request = urllib.request.Request(
        full,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    )
    opener = _opener_for(full)
    response = None
    try:
        try:
            response = opener.open(request, timeout=timeout)
            body = response.read(4 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            try:
                detail = _error_detail(exc.read())
            except Exception:
                detail = ""
            if exc.code == 429:
                raise PhotoSearchError(
                    "Photo search is rate-limited right now. Wait a moment and try again."
                ) from None
            if exc.code in (401, 403):
                raise PhotoSearchError(
                    f"Photo search was refused by the service (HTTP {exc.code})."
                ) from None
            if exc.code >= 500:
                raise PhotoSearchError(
                    f"The photo service is having trouble (HTTP {exc.code}). Try again shortly."
                ) from None
            suffix = f": {detail}" if detail else ""
            raise PhotoSearchError(
                f"Photo search failed (HTTP {exc.code}){suffix}"
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise PhotoSearchError(
                    "Photo search timed out. Check your connection and try again."
                ) from None
            raise PhotoSearchError(
                f"Could not reach the photo service: {reason}"
            ) from None
        except (socket.timeout, TimeoutError):
            raise PhotoSearchError(
                "Photo search timed out. Check your connection and try again."
            ) from None
        if cancel_event is not None and cancel_event.is_set():
            raise PhotoSearchError("Search cancelled.")
        try:
            return json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            raise PhotoSearchError(
                "The photo service returned an unexpected response."
            ) from None
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def search_openverse(
    query: str,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    timeout: int = 25,
    cancel_event=None,
    endpoint: str | None = None,
) -> list[PhotoResult]:
    url = endpoint or OPENVERSE_ENDPOINT
    data = _get_json(
        url,
        {
            "q": query,
            "page": max(1, int(page)),
            "page_size": max(1, min(50, int(page_size))),
            "mature": "false",
        },
        timeout,
        cancel_event,
    )
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return []
    out: list[PhotoResult] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        image_url = str(item.get("url") or "").strip()
        thumb = str(item.get("thumbnail") or image_url).strip()
        if not image_url and not thumb:
            continue
        out.append(
            PhotoResult(
                title=_clean_text(item.get("title") or "Untitled"),
                creator=_clean_text(item.get("creator") or ""),
                license=_license_label(
                    str(item.get("license") or ""),
                    str(item.get("license_version") or ""),
                ),
                license_url=str(item.get("license_url") or "").strip(),
                source="Openverse",
                page_url=str(item.get("foreign_landing_url") or "").strip(),
                image_url=image_url or thumb,
                thumbnail_url=thumb or image_url,
                width=_to_int(item.get("width")),
                height=_to_int(item.get("height")),
            )
        )
    return out


def _wm_meta(info: dict, key: str) -> str:
    ext = info.get("extmetadata") or {}
    if not isinstance(ext, dict):
        return ""
    value = ext.get(key)
    if isinstance(value, dict):
        return _clean_text(value.get("value"))
    return ""


def search_wikimedia(
    query: str,
    limit: int = DEFAULT_PAGE_SIZE,
    timeout: int = 25,
    cancel_event=None,
    endpoint: str | None = None,
) -> list[PhotoResult]:
    url = endpoint or WIKIMEDIA_ENDPOINT
    data = _get_json(
        url,
        {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query}",
            "gsrnamespace": "6",
            "gsrlimit": str(max(1, min(50, int(limit)))),
            "prop": "imageinfo",
            "iiprop": "url|size|extmetadata",
            "iiurlwidth": "480",
        },
        timeout,
        cancel_event,
    )
    pages: list = []
    if isinstance(data, dict):
        query_obj = data.get("query")
        if isinstance(query_obj, dict):
            raw_pages = query_obj.get("pages")
            if isinstance(raw_pages, list):
                pages = raw_pages
            elif isinstance(raw_pages, dict):
                pages = list(raw_pages.values())
    pages = sorted(
        (p for p in pages if isinstance(p, dict)),
        key=lambda p: _to_int(p.get("index")),
    )
    out: list[PhotoResult] = []
    for page in pages:
        infos = page.get("imageinfo")
        if not isinstance(infos, list) or not infos or not isinstance(infos[0], dict):
            continue
        info = infos[0]
        image_url = str(info.get("url") or "").strip()
        thumb = str(info.get("thumburl") or image_url).strip()
        if not image_url and not thumb:
            continue
        title = _clean_text(page.get("title") or "Untitled")
        if title.lower().startswith("file:"):
            title = title[5:].strip()
        title = re.sub(
            r"\.(jpe?g|png|gif|webp|tiff?|bmp|svg)$", "", title, flags=re.I
        ).strip()
        out.append(
            PhotoResult(
                title=title or "Untitled",
                creator=_wm_meta(info, "Artist"),
                license=_wm_meta(info, "LicenseShortName"),
                license_url=_wm_meta(info, "LicenseUrl"),
                source="Wikimedia Commons",
                page_url=str(info.get("descriptionurl") or "").strip(),
                image_url=image_url or thumb,
                thumbnail_url=thumb or image_url,
                width=_to_int(info.get("width")),
                height=_to_int(info.get("height")),
            )
        )
    return out


def search_photos(
    query: str,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    timeout: int = 25,
    cancel_event=None,
    openverse_endpoint: str | None = None,
    wikimedia_endpoint: str | None = None,
) -> list[PhotoResult]:
    """Return free photos matching *query* (Openverse, then Wikimedia Commons)."""
    query = " ".join((query or "").split())
    if not query:
        raise PhotoSearchError("Type something to search for.")
    errors: list[str] = []
    try:
        results = search_openverse(
            query,
            page=page,
            page_size=page_size,
            timeout=timeout,
            cancel_event=cancel_event,
            endpoint=openverse_endpoint,
        )
        if results:
            return results
    except PhotoSearchError as exc:
        if cancel_event is not None and cancel_event.is_set():
            raise PhotoSearchError("Search cancelled.") from None
        errors.append(str(exc))
    if page <= 1:
        try:
            results = search_wikimedia(
                query,
                limit=page_size,
                timeout=timeout,
                cancel_event=cancel_event,
                endpoint=wikimedia_endpoint,
            )
            if results:
                return results
        except PhotoSearchError as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise PhotoSearchError("Search cancelled.") from None
            errors.append(str(exc))
    if errors:
        # Prefer the Commons error if Openverse failed for a transient reason
        # and Commons gave the final word; otherwise report both briefly.
        raise PhotoSearchError(" \u2014 ".join(dict.fromkeys(errors)))
    return []


def download_image(
    url: str,
    *,
    timeout: int = 30,
    max_bytes: int = MAX_IMAGE_BYTES,
    cancel_event=None,
) -> bytes:
    """Download an image URL (or decode a data: URL) into bytes."""
    url = str(url or "").strip()
    if not url:
        raise PhotoSearchError("That photo has no image address.")
    if url.startswith("data:"):
        header, _, payload = url[5:].partition(",")
        try:
            if ";base64" in header.lower():
                raw = base64.b64decode(payload)
            else:
                raw = urllib.parse.unquote_to_bytes(payload)
        except Exception:
            raise PhotoSearchError("That image link is invalid.") from None
        if not raw:
            raise PhotoSearchError("That image link is empty.")
        if len(raw) > max_bytes:
            raise PhotoSearchError("That image is too large to insert.")
        return raw
    if not url.startswith(("http://", "https://")):
        raise PhotoSearchError("Unsupported image address.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
    )
    opener = _opener_for(url)
    response = None
    try:
        try:
            response = opener.open(request, timeout=timeout)
            chunks: list[bytes] = []
            total = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise PhotoSearchError("Download cancelled.")
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise PhotoSearchError("That image is too large to insert.")
                chunks.append(chunk)
            data = b"".join(chunks)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise PhotoSearchError(
                    "That photo is no longer available on the source site."
                ) from None
            raise PhotoSearchError(
                f"Could not download the photo (HTTP {exc.code})."
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise PhotoSearchError("Downloading the photo timed out.") from None
            raise PhotoSearchError(f"Could not download the photo: {reason}") from None
        except (socket.timeout, TimeoutError):
            raise PhotoSearchError("Downloading the photo timed out.") from None
        if not data:
            raise PhotoSearchError("The photo download was empty.")
        return data
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
