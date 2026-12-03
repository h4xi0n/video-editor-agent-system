"""Stdlib-only Openverse CC0/PDM sound-effect client and local attribution cache."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict

ALLOWED_LICENSES = frozenset({"cc0", "pdm"})
DEFAULT_CACHE_DIR = Path(".veas/sfx_cache")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")


class OpenverseSfxError(RuntimeError):
    """Raised when querying or downloading from Openverse fails."""


class OpenverseSfxResult(BaseModel):
    """Metadata and optional cached path for an Openverse CC0/PDM sound effect."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    title: str
    license: str
    url: str
    creator: Optional[str] = None
    duration_ms: Optional[int] = None
    local_path: Optional[Path] = None


def _sanitize_filename(title: str, item_id: str, url: str) -> str:
    """Build a traversal-safe cache filename inside the cache directory."""
    raw_stem = _SAFE_NAME_RE.sub("_", title).strip("_")[:48] or "sfx"
    safe_id = _SAFE_NAME_RE.sub("", item_id)[:16] or "item"
    parsed_path = urllib.parse.urlparse(url).path
    ext = Path(parsed_path).suffix.lower()
    if ext not in {".wav", ".mp3", ".ogg", ".flac", ".m4a"}:
        ext = ".wav"
    return f"{raw_stem}_{safe_id}{ext}"


class OpenverseSfxClient:
    """Offline-safe Openverse API client using only Python stdlib urllib."""

    BASE_URL = "https://api.openverse.org/v1/audio/"

    def __init__(self, user_agent: str = "VEAS-SFX-Fetcher/1.0") -> None:
        self.user_agent = user_agent

    def search(
        self,
        query: str,
        *,
        category: Optional[str] = "sound_effect",
        page_size: int = 10,
        timeout_sec: float = 10.0,
    ) -> List[OpenverseSfxResult]:
        """Search Openverse for CC0/PDM audio matching `query`."""
        query_params: Dict[str, Any] = {
            "q": query,
            "license": "cc0,pdm",
            "page_size": page_size,
        }
        if category is not None:
            query_params["category"] = category
        params = urllib.parse.urlencode(query_params)
        req = urllib.request.Request(
            f"{self.BASE_URL}?{params}",
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise OpenverseSfxError(
                f"Openverse HTTP {exc.code} while searching '{query}': {exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise OpenverseSfxError(f"Openverse request failed for '{query}': {exc}") from exc

        results: List[OpenverseSfxResult] = []
        for item in payload.get("results", []):
            lic = str(item.get("license", "")).strip().lower()
            audio_url = str(item.get("url", "")).strip()
            if lic not in ALLOWED_LICENSES or not audio_url:
                continue
            results.append(
                OpenverseSfxResult(
                    id=str(item.get("id", "unknown")),
                    title=str(item.get("title") or query),
                    license=lic,
                    url=audio_url,
                    creator=item.get("creator"),
                    duration_ms=item.get("duration"),
                )
            )
        return results

    def fetch_to_cache(
        self,
        query: str,
        *,
        category: Optional[str] = "sound_effect",
        cache_dir: Optional[Path] = None,
        timeout_sec: float = 15.0,
    ) -> OpenverseSfxResult:
        """Search Openverse and download the first CC0/PDM match into `cache_dir`."""
        matches = self.search(query, category=category, timeout_sec=timeout_sec)
        if not matches:
            raise OpenverseSfxError(f"No CC0/PDM sound effects found for '{query}'")

        chosen = matches[0]
        target_dir = (cache_dir or DEFAULT_CACHE_DIR).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)

        filename = _sanitize_filename(chosen.title, chosen.id, chosen.url)
        dest_path = (target_dir / filename).resolve()
        if dest_path.parent != target_dir:
            raise OpenverseSfxError(f"Unsafe cache destination rejected: {dest_path}")

        dl_req = urllib.request.Request(
            chosen.url,
            headers={"User-Agent": self.user_agent},
        )
        try:
            with urllib.request.urlopen(dl_req, timeout=timeout_sec) as resp:
                audio_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            raise OpenverseSfxError(
                f"Openverse HTTP {exc.code} downloading '{chosen.url}': {exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OpenverseSfxError(f"Failed downloading '{chosen.url}': {exc}") from exc

        if not audio_bytes:
            raise OpenverseSfxError(f"Empty audio payload returned for '{chosen.url}'")

        dest_path.write_bytes(audio_bytes)

        index_path = target_dir / "index.json"
        index_data: Dict[str, Any] = {}
        if index_path.exists():
            try:
                loaded = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    index_data = loaded
            except json.JSONDecodeError:
                index_data = {}

        index_data[chosen.id] = {
            "id": chosen.id,
            "title": chosen.title,
            "license": chosen.license,
            "creator": chosen.creator,
            "url": chosen.url,
            "query": query,
            "filename": filename,
        }
        index_path.write_text(json.dumps(index_data, indent=2), encoding="utf-8")

        return chosen.model_copy(update={"local_path": dest_path})
