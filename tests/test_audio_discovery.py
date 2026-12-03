"""Offline mocked unit tests for VEAS-07 AudioDiscoveryService and Openverse category param."""

from __future__ import annotations

import json
import logging
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from veas.creative.audio_discovery import (
    AudioDiscoveryError,
    AudioDiscoveryService,
    _resolve_safe_dest,
    _sanitize_cache_stem,
)
from veas.creative.sfx_fetcher import OpenverseSfxClient, OpenverseSfxResult
from veas.models.creative import AudioDiscoveryRequest


def _mock_ffprobe_ok(duration: float = 12.5, sample_rate: int = 44100):
    payload = json.dumps(
        {
            "format": {"duration": str(duration)},
            "streams": [{"codec_type": "audio", "sample_rate": str(sample_rate)}],
        }
    )

    def _runner(cmd, capture_output=True, text=True, check=True):
        res = MagicMock()
        res.stdout = payload
        res.stderr = ""
        res.returncode = 0
        return res

    return _runner


def test_cache_hit_within_ttl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """VEAS-07 #1: Cache hit within TTL returns cached result without calling providers."""
    cache_dir = tmp_path / "audio_cache"
    cache_dir.mkdir(parents=True)
    wav_path = cache_dir / "lofi_beat_abc123.wav"
    wav_path.write_bytes(b"RIFF....WAVE")

    now = 1_700_000_000.0
    monkeypatch.setattr("veas.creative.audio_discovery.time.time", lambda: now)

    index_data = {
        "any:lofi beat": {
            "query": "lofi beat",
            "track_id": "abc123",
            "title": "Lofi Beat",
            "artist": "Synth",
            "filename": wav_path.name,
            "license_tier": "commercial_reference_only",
            "license_warning": "COMMERCIAL_REFERENCE_ONLY",
            "source_url": "https://youtube.com/watch?v=abc123",
            "cached_at": now - 60.0,
        }
    }
    (cache_dir / "index.json").write_text(json.dumps(index_data), encoding="utf-8")

    monkeypatch.setattr(
        "veas.creative.audio_discovery.subprocess.run",
        _mock_ffprobe_ok(duration=15.0, sample_rate=48000),
    )

    service = AudioDiscoveryService(cache_dir=cache_dir)
    monkeypatch.setattr(
        service,
        "_fetch_tier2_ytmusic_ytdlp",
        lambda **kwargs: pytest.fail("Provider should not be called on cache hit"),
    )

    res = service.discover_and_fetch(AudioDiscoveryRequest(query="  Lofi   Beat  "))
    assert res.cache_hit is True
    assert res.provider == "cache"
    assert res.local_path == wav_path.resolve()
    assert res.duration_sec == 15.0
    assert res.sample_rate_hz == 48000


def test_cache_expired_triggers_fresh_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VEAS-07 #2: Expired TTL triggers fresh provider fetch and updates index.json."""
    cache_dir = tmp_path / "audio_cache"
    cache_dir.mkdir(parents=True)
    old_wav = cache_dir / "old_track_old1.wav"
    old_wav.write_bytes(b"RIFF....WAVE")

    now = 1_700_000_000.0
    monkeypatch.setattr("veas.creative.audio_discovery.time.time", lambda: now)

    index_data = {
        "cc0:ambient pad": {
            "query": "ambient pad",
            "track_id": "old1",
            "title": "Old Track",
            "filename": old_wav.name,
            "license_tier": "cc0_pdm",
            "cached_at": now - (200 * 3600.0),  # > 168h TTL
        }
    }
    (cache_dir / "index.json").write_text(json.dumps(index_data), encoding="utf-8")

    fresh_wav = cache_dir / "Fresh_Pad_new1.wav"
    fresh_wav.write_bytes(b"RIFF....WAVE")

    monkeypatch.setattr(
        OpenverseSfxClient,
        "fetch_to_cache",
        lambda self, q, *, category="sound_effect", cache_dir=None, timeout_sec=15.0: (
            OpenverseSfxResult(
                id="new1",
                title="Fresh Pad",
                license="cc0",
                url="https://openverse.org/new1.wav",
                local_path=fresh_wav,
            )
        ),
    )
    monkeypatch.setattr(
        "veas.creative.audio_discovery.subprocess.run",
        _mock_ffprobe_ok(duration=22.0, sample_rate=44100),
    )

    service = AudioDiscoveryService(cache_dir=cache_dir)
    res = service.discover_and_fetch(AudioDiscoveryRequest(query="ambient pad", cc0_only=True))
    assert res.cache_hit is False
    assert res.track_id == "new1"
    assert res.provider == "openverse"
    updated_idx = json.loads((cache_dir / "index.json").read_text(encoding="utf-8"))
    assert updated_idx["cc0:ambient pad"]["track_id"] == "new1"


def test_empty_query_raises_error(tmp_path: Path) -> None:
    """VEAS-07 #3: Empty or whitespace-only query fails fast with AudioDiscoveryError."""
    service = AudioDiscoveryService(cache_dir=tmp_path / "audio_cache")
    with pytest.raises(AudioDiscoveryError, match="empty"):
        service.discover_and_fetch(AudioDiscoveryRequest(query="   \t\n  "))


def test_tier2_ytmusic_ytdlp_default_and_license_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VEAS-07 #4: Default mode skips instagrapi and uses ytmusicapi + yt-dlp with commercial warning."""
    cache_dir = tmp_path / "audio_cache"

    fake_ytmusic_mod = types.ModuleType("ytmusicapi")

    class FakeYTMusic:
        def search(self, query, filter="songs", limit=5):
            return [
                {
                    "videoId": "vid999",
                    "title": "Night Drive",
                    "artists": [{"name": "Kavinsky"}],
                }
            ]

    fake_ytmusic_mod.YTMusic = FakeYTMusic  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ytmusicapi", fake_ytmusic_mod)

    def fake_run(cmd, capture_output=True, text=True, check=True):
        if "yt-dlp" in str(cmd[0]):
            # Create expected output WAV
            wav_file = cache_dir / "Night_Drive_vid999.wav"
            wav_file.parent.mkdir(parents=True, exist_ok=True)
            wav_file.write_bytes(b"RIFF....WAVE")
            res = MagicMock()
            res.returncode = 0
            return res
        return _mock_ffprobe_ok(duration=30.0, sample_rate=44100)(cmd)

    monkeypatch.setattr("veas.creative.audio_discovery.subprocess.run", fake_run)

    service = AudioDiscoveryService(cache_dir=cache_dir, ytdlp_bin="yt-dlp", ffprobe_bin="ffprobe")
    res = service.discover_and_fetch(AudioDiscoveryRequest(query="night drive"))

    assert res.provider == "ytmusic_ytdlp"
    assert res.track_id == "vid999"
    assert res.artist == "Kavinsky"
    assert res.license_tier == "commercial_reference_only"
    assert res.license_warning is not None
    assert "COMMERCIAL_REFERENCE_ONLY" in res.license_warning


def test_tier1_instagrapi_rate_limit_fallback_no_secret_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """VEAS-07 #5: instagrapi 429 aborts cleanly without leaking secrets and falls back to Tier 2."""
    cache_dir = tmp_path / "audio_cache"
    fake_ig_mod = types.ModuleType("instagrapi")

    class FakeRateLimitError(Exception):
        pass

    class FakeClient:
        def load_settings(self, path):
            pass

        def search_music(self, query):
            raise FakeRateLimitError("429 Too Many Requests: session_token=SECRET_XYZ_123")

    fake_ig_mod.Client = FakeClient  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "instagrapi", fake_ig_mod)
    monkeypatch.setitem(sys.modules, "ytmusicapi", None)

    def fake_run(cmd, capture_output=True, text=True, check=True):
        if "yt-dlp" in str(cmd[0]):
            wav_file = cache_dir / "viral_sound_yt_search.wav"
            wav_file.parent.mkdir(parents=True, exist_ok=True)
            wav_file.write_bytes(b"RIFF....WAVE")
            return MagicMock(returncode=0)
        return _mock_ffprobe_ok(duration=18.0, sample_rate=44100)(cmd)

    monkeypatch.setattr("veas.creative.audio_discovery.subprocess.run", fake_run)

    service = AudioDiscoveryService(cache_dir=cache_dir, ytdlp_bin="yt-dlp", ffprobe_bin="ffprobe")
    with caplog.at_level(logging.WARNING):
        res = service.discover_and_fetch(
            AudioDiscoveryRequest(query="viral sound", allow_instagram_api=True)
        )

    assert res.provider == "ytmusic_ytdlp"
    assert "SECRET_XYZ_123" not in caplog.text


def test_cc0_only_openverse_music_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """VEAS-07 #6: cc0_only=True uses OpenverseSfxClient(category='music') with no warning."""
    cache_dir = tmp_path / "audio_cache"
    cache_dir.mkdir(parents=True)
    cc0_wav = cache_dir / "Calm_Loop_ov42.wav"
    cc0_wav.write_bytes(b"RIFF....WAVE")

    captured_categories = []

    def fake_fetch(self, query, *, category="sound_effect", cache_dir=None, timeout_sec=15.0):
        captured_categories.append(category)
        return OpenverseSfxResult(
            id="ov42",
            title="Calm Loop",
            license="cc0",
            url="https://openverse.org/ov42.wav",
            local_path=cc0_wav,
        )

    monkeypatch.setattr(OpenverseSfxClient, "fetch_to_cache", fake_fetch)
    monkeypatch.setattr(
        "veas.creative.audio_discovery.subprocess.run",
        _mock_ffprobe_ok(duration=25.0, sample_rate=44100),
    )

    service = AudioDiscoveryService(cache_dir=cache_dir)
    res = service.discover_and_fetch(AudioDiscoveryRequest(query="calm loop", cc0_only=True))

    assert captured_categories == ["music"]
    assert res.provider == "openverse"
    assert res.license_tier == "cc0_pdm"
    assert res.license_warning is None


def test_openverse_category_param_backward_compat(monkeypatch: pytest.MonkeyPatch) -> None:
    """VEAS-07 #7: OpenverseSfxClient.search preserves default sound_effect, supports music & None."""
    seen_urls: list[str] = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"results": []}'

    def fake_urlopen(req, timeout=10.0):
        seen_urls.append(req.full_url)
        return FakeResp()

    monkeypatch.setattr("veas.creative.sfx_fetcher.urllib.request.urlopen", fake_urlopen)

    client = OpenverseSfxClient()
    client.search("whoosh")
    client.search("ambient", category="music")
    client.search("generic", category=None)

    assert "category=sound_effect" in seen_urls[0]
    assert "category=music" in seen_urls[1]
    assert "category=" not in seen_urls[2]


def test_path_traversal_and_ffprobe_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """VEAS-07 #8: Path traversal is sanitized/rejected; zero-duration or missing-audio fails."""
    cache_dir = tmp_path / "audio_cache"
    cache_dir.mkdir(parents=True)

    stem = _sanitize_cache_stem("../../etc/passwd; rm -rf /", "../id!")
    assert "/" not in stem and "\\" not in stem and ".." not in stem
    safe = _resolve_safe_dest(cache_dir, f"{stem}.wav")
    assert safe.is_relative_to(cache_dir.resolve())

    with pytest.raises(AudioDiscoveryError, match="Unsafe cache destination"):
        _resolve_safe_dest(cache_dir, "../../evil.wav")

    bad_wav = cache_dir / "bad.wav"
    bad_wav.write_bytes(b"corrupt")

    # Zero-duration ffprobe
    monkeypatch.setattr(
        "veas.creative.audio_discovery.subprocess.run",
        _mock_ffprobe_ok(duration=0.0, sample_rate=44100),
    )
    service = AudioDiscoveryService(cache_dir=cache_dir)
    monkeypatch.setattr(
        OpenverseSfxClient,
        "fetch_to_cache",
        lambda self, q, *, category="sound_effect", cache_dir=None, timeout_sec=15.0: (
            OpenverseSfxResult(
                id="bad",
                title="Bad",
                license="cc0",
                url="https://openverse.org/bad.wav",
                local_path=bad_wav,
            )
        ),
    )
    with pytest.raises(AudioDiscoveryError, match="Zero or negative"):
        service.discover_and_fetch(AudioDiscoveryRequest(query="bad", cc0_only=True))

    # Missing audio stream
    def _no_audio_runner(cmd, capture_output=True, text=True, check=True):
        res = MagicMock()
        res.stdout = json.dumps(
            {"format": {"duration": "10.0"}, "streams": [{"codec_type": "video"}]}
        )
        return res

    monkeypatch.setattr("veas.creative.audio_discovery.subprocess.run", _no_audio_runner)
    with pytest.raises(AudioDiscoveryError, match="No audio streams"):
        service.discover_and_fetch(AudioDiscoveryRequest(query="bad", cc0_only=True))


def test_identify_reference_audio_shazamio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """VEAS-07 #9: identify_reference_audio parses shazamio output and errors clearly if missing."""
    video = tmp_path / "ref.mp4"
    video.write_bytes(b"fake_video")
    service = AudioDiscoveryService(cache_dir=tmp_path / "audio_cache")

    # Missing shazamio extra
    monkeypatch.setitem(sys.modules, "shazamio", None)
    with pytest.raises(AudioDiscoveryError, match="shazamio is not installed"):
        service.identify_reference_audio(video)

    # Mocked shazamio
    fake_shazam_mod = types.ModuleType("shazamio")

    class FakeShazam:
        async def recognize(self, path: str):
            return {
                "track": {
                    "key": "shz_42",
                    "title": "Midnight City",
                    "subtitle": "M83",
                    "url": "https://www.shazam.com/track/42",
                }
            }

    fake_shazam_mod.Shazam = FakeShazam  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "shazamio", fake_shazam_mod)

    candidate = service.identify_reference_audio(video)
    assert candidate.track_id == "shz_42"
    assert candidate.title == "Midnight City"
    assert candidate.artist == "M83"
    assert candidate.license_tier == "commercial_reference_only"
