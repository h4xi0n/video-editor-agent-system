"""Tiered trending audio discovery, acquisition, and local TTL cache."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from veas.creative.sfx_fetcher import _SAFE_NAME_RE, OpenverseSfxClient, OpenverseSfxError
from veas.models.creative import (
    AudioAcquisitionResult,
    AudioCandidate,
    AudioDiscoveryRequest,
    AudioLicenseTier,
    AudioProviderName,
)

logger = logging.getLogger(__name__)

DEFAULT_AUDIO_CACHE_DIR = Path(".veas/audio_cache")
COMMERCIAL_LICENSE_WARNING = "COMMERCIAL_REFERENCE_ONLY: Track is not CC0/PDM; verify rights before commercial redistribution."
_WHITESPACE_RE = re.compile(r"\s+")


class AudioDiscoveryError(RuntimeError):
    """Raised when audio discovery, download, or ffprobe validation fails."""


def _normalize_query(query: str) -> str:
    """Normalize and validate an audio discovery query string."""
    cleaned = _WHITESPACE_RE.sub(" ", query.strip())
    if not cleaned:
        raise AudioDiscoveryError("Audio discovery query cannot be empty.")
    return cleaned


def _cache_key(normalized_query: str, cc0_only: bool) -> str:
    """Build deterministic cache key for query + licensing mode."""
    prefix = "cc0" if cc0_only else "any"
    return f"{prefix}:{normalized_query.lower()}"


def _is_url(value: str) -> bool:
    """Return True when value looks like an HTTP(S) URL."""
    lowered = value.lower()
    return lowered.startswith("http://") or lowered.startswith("https://")


def _sanitize_cache_stem(title: str, track_id: str) -> str:
    """Build a traversal-safe filename stem for cached audio."""
    safe_title = _SAFE_NAME_RE.sub("_", title).strip("_")[:48] or "audio"
    safe_id = _SAFE_NAME_RE.sub("", track_id)[:16] or "track"
    return f"{safe_title}_{safe_id}"


def _resolve_safe_dest(cache_dir: Path, filename: str) -> Path:
    """Resolve destination path and verify it stays strictly inside cache_dir."""
    resolved_dir = cache_dir.resolve()
    dest = (resolved_dir / filename).resolve()
    if not dest.is_relative_to(resolved_dir) or dest == resolved_dir:
        raise AudioDiscoveryError(f"Unsafe cache destination rejected: {dest}")
    return dest


def _probe_audio_file(
    audio_path: Path, ffprobe_bin: Optional[str] = None
) -> Tuple[float, Optional[int]]:
    """Validate an audio file with ffprobe and return (duration_sec, sample_rate_hz)."""
    if not audio_path.exists() or not audio_path.is_file():
        raise AudioDiscoveryError(f"Audio file does not exist: {audio_path}")

    bin_path = ffprobe_bin or shutil.which("ffprobe") or "ffprobe"
    cmd = [
        bin_path,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(audio_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        payload = json.loads(res.stdout or "{}")
    except (subprocess.CalledProcessError, FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        raise AudioDiscoveryError(f"ffprobe validation failed for {audio_path}: {exc}") from exc

    streams = payload.get("streams") or []
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not audio_streams:
        raise AudioDiscoveryError(f"No audio streams found in {audio_path}")

    fmt_duration = (payload.get("format") or {}).get("duration")
    stream_duration = audio_streams[0].get("duration")
    raw_duration = fmt_duration if fmt_duration is not None else stream_duration
    try:
        duration_sec = float(raw_duration)
    except (TypeError, ValueError) as exc:
        raise AudioDiscoveryError(
            f"Invalid audio duration from ffprobe for {audio_path}: {raw_duration!r}"
        ) from exc

    if duration_sec <= 0.0:
        raise AudioDiscoveryError(
            f"Zero or negative audio duration ({duration_sec}s) for {audio_path}"
        )

    raw_sr = audio_streams[0].get("sample_rate")
    sample_rate_hz: Optional[int] = None
    if raw_sr is not None:
        try:
            sr_val = int(raw_sr)
            if sr_val > 0:
                sample_rate_hz = sr_val
        except (TypeError, ValueError):
            sample_rate_hz = None

    return duration_sec, sample_rate_hz


class AudioDiscoveryService:
    """Tiered trending audio discovery with local TTL cache and license tagging."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        ttl_hours: float = 168.0,
        ffprobe_bin: Optional[str] = None,
        ytdlp_bin: Optional[str] = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_AUDIO_CACHE_DIR
        self.ttl_hours = ttl_hours
        self.ffprobe_bin = ffprobe_bin
        self.ytdlp_bin = ytdlp_bin

    def discover_and_fetch(self, request: AudioDiscoveryRequest) -> AudioAcquisitionResult:
        """Discover and fetch an audio track using cache -> Tier 1 -> Tier 2 -> Tier 3."""
        normalized_query = _normalize_query(request.query)
        target_dir = (request.cache_dir or self.cache_dir).resolve()
        ttl_hours = request.ttl_hours or self.ttl_hours

        cached = self._lookup_cache(
            normalized_query=normalized_query,
            cc0_only=request.cc0_only,
            cache_dir=target_dir,
            ttl_hours=ttl_hours,
        )
        if cached is not None:
            return cached

        errors: List[str] = []

        if request.cc0_only:
            result = self._fetch_tier3_openverse(normalized_query, target_dir)
            self._save_cache_entry(
                normalized_query=normalized_query,
                cc0_only=True,
                cache_dir=target_dir,
                result=result,
            )
            return result

        # Tier 1: Opt-in social API (instagrapi)
        if request.allow_instagram_api:
            try:
                result = self._fetch_tier1_instagrapi(normalized_query, target_dir)
                self._save_cache_entry(
                    normalized_query=normalized_query,
                    cc0_only=False,
                    cache_dir=target_dir,
                    result=result,
                )
                return result
            except AudioDiscoveryError as exc:
                logger.warning("Tier 1 instagrapi aborted; falling back to Tier 2: %s", exc)
                errors.append(f"Tier 1: {exc}")

        # Tier 2: Default ban-safe ytmusicapi + yt-dlp
        try:
            result = self._fetch_tier2_ytmusic_ytdlp(
                query=normalized_query,
                cache_dir=target_dir,
                cookies_from_browser=request.cookies_from_browser,
            )
            self._save_cache_entry(
                normalized_query=normalized_query,
                cc0_only=False,
                cache_dir=target_dir,
                result=result,
            )
            return result
        except AudioDiscoveryError as exc:
            logger.warning("Tier 2 ytmusic/yt-dlp failed; falling back to Tier 3: %s", exc)
            errors.append(f"Tier 2: {exc}")

        # Tier 3: Openverse CC0/PDM fallback
        try:
            result = self._fetch_tier3_openverse(normalized_query, target_dir)
            self._save_cache_entry(
                normalized_query=normalized_query,
                cc0_only=False,
                cache_dir=target_dir,
                result=result,
            )
            return result
        except AudioDiscoveryError as exc:
            errors.append(f"Tier 3: {exc}")
            raise AudioDiscoveryError(
                f"All audio discovery tiers failed for '{normalized_query}': {'; '.join(errors)}"
            ) from exc

    def identify_reference_audio(self, video_path: Path) -> AudioCandidate:
        """Identify background music in a reference video using optional shazamio."""
        target = Path(video_path)
        if not target.exists():
            raise AudioDiscoveryError(f"Reference video not found: {target}")

        try:
            from shazamio import Shazam  # type: ignore[import-not-found]
        except ImportError as exc:
            raise AudioDiscoveryError(
                "shazamio is not installed. Install optional audio extras with: "
                "pip install -e '.[audio]'"
            ) from exc

        async def _recognize() -> Dict[str, Any]:
            shazam = Shazam()
            return await shazam.recognize(str(target))

        try:
            payload = asyncio.run(_recognize())
        except RuntimeError:
            # Fallback when invoked from an active event loop (asyncio.run raises RuntimeError)
            loop = asyncio.new_event_loop()
            try:
                payload = loop.run_until_complete(_recognize())
            finally:
                loop.close()
        except Exception as exc:
            raise AudioDiscoveryError(f"Shazam identification failed for {target}: {exc}") from exc

        track = payload.get("track") if isinstance(payload, dict) else None
        if not isinstance(track, dict) or not track.get("title"):
            raise AudioDiscoveryError(f"No matching audio track identified for {target}")

        return AudioCandidate(
            track_id=str(track.get("key") or "shazam_unknown"),
            title=str(track["title"]),
            artist=str(track["subtitle"]) if track.get("subtitle") else None,
            provider="ytmusic_ytdlp",
            source_url=str(track["url"]) if track.get("url") else None,
            license_tier="commercial_reference_only",
        )

    # ------------------------------------------------------------------
    # Cache Helpers
    # ------------------------------------------------------------------

    def _lookup_cache(
        self,
        *,
        normalized_query: str,
        cc0_only: bool,
        cache_dir: Path,
        ttl_hours: float,
    ) -> Optional[AudioAcquisitionResult]:
        index_path = cache_dir / "index.json"
        if not index_path.exists():
            return None

        try:
            raw = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, dict):
            return None

        entry = raw.get(_cache_key(normalized_query, cc0_only))
        if not entry and not cc0_only:
            # A CC0/PDM cache entry also satisfies unrestricted (cc0_only=False) queries
            entry = raw.get(_cache_key(normalized_query, True))
        if not isinstance(entry, dict):
            return None

        cached_at = entry.get("cached_at")
        if not isinstance(cached_at, (int, float)):
            return None
        if (time.time() - float(cached_at)) > ttl_hours * 3600.0:
            return None

        filename = entry.get("filename")
        if not isinstance(filename, str) or not filename:
            return None

        try:
            local_path = _resolve_safe_dest(cache_dir, filename)
            duration_sec, sample_rate_hz = _probe_audio_file(
                local_path, ffprobe_bin=self.ffprobe_bin
            )
        except AudioDiscoveryError:
            return None

        license_tier: AudioLicenseTier = entry.get("license_tier", "commercial_reference_only")
        if cc0_only and license_tier != "cc0_pdm":
            return None

        return AudioAcquisitionResult(
            query=normalized_query,
            provider="cache",
            track_id=str(entry.get("track_id") or "cached"),
            title=str(entry.get("title") or normalized_query),
            artist=entry.get("artist"),
            local_path=local_path,
            duration_sec=duration_sec,
            sample_rate_hz=sample_rate_hz,
            cache_hit=True,
            license_tier=license_tier,
            license_warning=entry.get("license_warning"),
            source_url=entry.get("source_url"),
        )

    def _save_cache_entry(
        self,
        *,
        normalized_query: str,
        cc0_only: bool,
        cache_dir: Path,
        result: AudioAcquisitionResult,
    ) -> None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        index_path = cache_dir / "index.json"
        index_data: Dict[str, Any] = {}
        if index_path.exists():
            try:
                loaded = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    index_data = loaded
            except (OSError, json.JSONDecodeError):
                index_data = {}

        key = _cache_key(normalized_query, cc0_only)
        index_data[key] = {
            "query": normalized_query,
            "track_id": result.track_id,
            "title": result.title,
            "artist": result.artist,
            "filename": result.local_path.name,
            "license_tier": result.license_tier,
            "license_warning": result.license_warning,
            "source_url": result.source_url,
            "cached_at": time.time(),
        }

        payload = json.dumps(index_data, indent=2)
        tmp_fd, tmp_name = tempfile.mkstemp(dir=str(cache_dir), prefix=".audio_idx_", suffix=".tmp")
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
            os.replace(tmp_name, index_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    # ------------------------------------------------------------------
    # Tiered Providers
    # ------------------------------------------------------------------

    def _fetch_tier1_instagrapi(self, query: str, cache_dir: Path) -> AudioAcquisitionResult:
        try:
            from instagrapi import Client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise AudioDiscoveryError(
                "instagrapi is not installed. Install optional social extras with: "
                "pip install -e '.[social]'"
            ) from exc

        try:
            client = Client()
            session_path = Path(".veas") / "instagram_session.json"
            if session_path.exists():
                client.load_settings(str(session_path))
            clips = client.search_music(query) if hasattr(client, "search_music") else []
            if not clips:
                raise AudioDiscoveryError(f"No Instagram audio matches for '{query}'")

            chosen = clips[0]
            track_id = str(getattr(chosen, "id", None) or getattr(chosen, "pk", "ig_track"))
            title = str(getattr(chosen, "title", None) or query)
            artist = getattr(chosen, "display_artist", None)
            download_url = getattr(chosen, "progressive_download_url", None)

            cache_dir.mkdir(parents=True, exist_ok=True)
            stem = _sanitize_cache_stem(title, track_id)
            dest_path = _resolve_safe_dest(cache_dir, f"{stem}.wav")

            if hasattr(client, "track_download_by_url") and download_url:
                client.track_download_by_url(download_url, str(dest_path))
            else:
                raise AudioDiscoveryError("Instagram track lacks downloadable audio URL")
        except AudioDiscoveryError:
            raise
        except Exception as exc:
            err_name = type(exc).__name__
            # Never log credentials/tokens/passwords from exception payloads
            raise AudioDiscoveryError(
                f"Instagram audio lookup aborted ({err_name}); verify session or use Tier 2."
            ) from exc

        duration_sec, sample_rate_hz = _probe_audio_file(dest_path, ffprobe_bin=self.ffprobe_bin)
        return AudioAcquisitionResult(
            query=query,
            provider="instagrapi",
            track_id=track_id,
            title=title,
            artist=str(artist) if artist else None,
            local_path=dest_path,
            duration_sec=duration_sec,
            sample_rate_hz=sample_rate_hz,
            cache_hit=False,
            license_tier="commercial_reference_only",
            license_warning=COMMERCIAL_LICENSE_WARNING,
            source_url=str(download_url) if download_url else None,
        )

    def _fetch_tier2_ytmusic_ytdlp(
        self,
        *,
        query: str,
        cache_dir: Path,
        cookies_from_browser: Optional[str] = None,
    ) -> AudioAcquisitionResult:
        ytdlp_bin = self.ytdlp_bin or shutil.which("yt-dlp") or "yt-dlp"
        cache_dir.mkdir(parents=True, exist_ok=True)

        provider: AudioProviderName = "ytdlp_url" if _is_url(query) else "ytmusic_ytdlp"
        track_id = "yt_direct" if _is_url(query) else "yt_search"
        title = query
        artist: Optional[str] = None
        target_spec = query

        if not _is_url(query):
            candidate = self._search_ytmusic(query)
            if candidate is not None:
                track_id = candidate.track_id
                title = candidate.title
                artist = candidate.artist
                target_spec = candidate.source_url or f"ytsearch5:{query}"
            else:
                target_spec = f"ytsearch5:{query}"

        stem = _sanitize_cache_stem(title, track_id)
        dest_path = _resolve_safe_dest(cache_dir, f"{stem}.wav")
        out_template = str(_resolve_safe_dest(cache_dir, f"{stem}.%(ext)s"))

        cmd = [
            ytdlp_bin,
            "--no-playlist",
            "-x",
            "--audio-format",
            "wav",
            "-o",
            out_template,
        ]
        if cookies_from_browser:
            cmd.extend(["--cookies-from-browser", cookies_from_browser])
        cmd.append(target_spec)

        try:
            subprocess.run(cmd, capture_output=True, text=True, check=True)
        except (subprocess.CalledProcessError, FileNotFoundError, OSError) as exc:
            raise AudioDiscoveryError(
                f"yt-dlp audio extraction failed for '{query}': {exc}"
            ) from exc

        duration_sec, sample_rate_hz = _probe_audio_file(dest_path, ffprobe_bin=self.ffprobe_bin)
        return AudioAcquisitionResult(
            query=query,
            provider=provider,
            track_id=track_id,
            title=title,
            artist=artist,
            local_path=dest_path,
            duration_sec=duration_sec,
            sample_rate_hz=sample_rate_hz,
            cache_hit=False,
            license_tier="commercial_reference_only",
            license_warning=COMMERCIAL_LICENSE_WARNING,
            source_url=target_spec if _is_url(target_spec) else None,
        )

    @staticmethod
    def _search_ytmusic(query: str) -> Optional[AudioCandidate]:
        try:
            from ytmusicapi import YTMusic  # type: ignore[import-not-found]
        except ImportError:
            return None

        try:
            ytm = YTMusic()
            results = ytm.search(query, filter="songs", limit=5)
        except Exception:
            return None

        if not isinstance(results, list) or not results:
            return None

        top = results[0]
        if not isinstance(top, dict):
            return None
        video_id = str(top.get("videoId") or "").strip()
        if not video_id:
            return None
        title = str(top.get("title") or query).strip()
        artists_raw = top.get("artists") or []
        artist_names = [
            str(a.get("name")).strip() for a in artists_raw if isinstance(a, dict) and a.get("name")
        ]
        artist = ", ".join(artist_names) if artist_names else None
        return AudioCandidate(
            track_id=video_id,
            title=title,
            artist=artist,
            provider="ytmusic_ytdlp",
            source_url=f"https://www.youtube.com/watch?v={video_id}",
            license_tier="commercial_reference_only",
        )

    def _fetch_tier3_openverse(self, query: str, cache_dir: Path) -> AudioAcquisitionResult:
        client = OpenverseSfxClient()
        try:
            res = client.fetch_to_cache(query, category="music", cache_dir=cache_dir)
        except OpenverseSfxError as exc:
            raise AudioDiscoveryError(f"Openverse music fallback failed: {exc}") from exc

        if res.local_path is None:
            raise AudioDiscoveryError("Openverse did not return a local file path.")

        safe_path = _resolve_safe_dest(cache_dir, res.local_path.name)
        duration_sec, sample_rate_hz = _probe_audio_file(safe_path, ffprobe_bin=self.ffprobe_bin)
        return AudioAcquisitionResult(
            query=query,
            provider="openverse",
            track_id=res.id,
            title=res.title,
            artist=res.creator,
            local_path=safe_path,
            duration_sec=duration_sec,
            sample_rate_hz=sample_rate_hz,
            cache_hit=False,
            license_tier="cc0_pdm",
            license_warning=None,
            source_url=res.url,
        )
