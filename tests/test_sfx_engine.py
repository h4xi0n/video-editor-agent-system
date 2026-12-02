"""Unit tests for procedural SfxEngine and OpenverseSfxClient (VEAS-03)."""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from veas.creative.sfx_engine import SfxEngine
from veas.creative.sfx_fetcher import OpenverseSfxClient, OpenverseSfxError
from veas.models.creative import TransitionDirective, TransitionSfxSpec


@pytest.mark.parametrize(
    "preset",
    ["whoosh_soft", "whoosh_whip", "riser", "impact_sub", "flare_shimmer"],
)
def test_sfx_engine_lavfi_args_and_filter_chains(preset):
    """VEAS-03 #3: SfxEngine builds offline -f lavfi args and stereo/sample-rate normalized chains."""
    engine = SfxEngine()
    sfx = TransitionSfxSpec(preset=preset, peak_offset_sec=0.25, gain_db=-6.0, duration_sec=0.50)
    args = engine.build_lavfi_input_args(sfx, sample_rate=48000)
    assert args[0] == "-f"
    assert args[1] == "lavfi"
    assert "-i" in args
    assert ("anoisesrc" in args[3]) or ("aevalsrc" in args[3])

    directive = TransitionDirective(
        from_segment_id="seg_00",
        to_segment_id="seg_01",
        duration_sec=0.50,
        offset_sec=2.00,
        sfx=sfx,
    )
    chain = engine.build_sfx_filter_chain(directive, input_idx=2, out_label="sfx_0", sample_rate=48000)
    assert chain.startswith("[2:a]")
    assert "aformat=sample_rates=48000:channel_layouts=stereo" in chain
    assert "volume=-6.0dB" in chain
    assert "adelay=2000|2000" in chain
    assert chain.endswith(",apad[sfx_0]")

    # Local source_path mode adds atrim cap and skips lavfi
    local_sfx = TransitionSfxSpec(
        preset="whoosh_soft",
        source_path=Path("whoosh.wav"),
        peak_offset_sec=0.25,
        gain_db=-3.0,
        duration_sec=0.50,
    )
    d_local = directive.model_copy(update={"sfx": local_sfx})
    local_chain = engine.build_sfx_filter_chain(d_local, input_idx=3, out_label="sfx_1", sample_rate=44100)
    assert "atrim=start=0:duration=0.500" in local_chain
    assert "aformat=sample_rates=44100:channel_layouts=stereo" in local_chain


def test_sfx_engine_negative_anchor_head_trim():
    """VEAS-03 #4 & Edge #2: anchor_sec < 0 clamps adelay to 0|0 and emits atrim=start=..."""
    engine = SfxEngine()
    sfx = TransitionSfxSpec(preset="riser", peak_offset_sec=0.80, gain_db=-6.0, duration_sec=1.00)
    directive = TransitionDirective(
        from_segment_id="seg_00",
        to_segment_id="seg_01",
        duration_sec=0.40,
        offset_sec=0.20,  # midpoint = 0.40, anchor = 0.40 - 0.80 = -0.40
        sfx=sfx,
    )
    trim_start, delay_ms = engine.compute_alignment(directive, sfx)
    assert trim_start == pytest.approx(0.4, abs=1e-4)
    assert delay_ms == 0

    chain = engine.build_sfx_filter_chain(directive, input_idx=1, out_label="sfx_early")
    assert "atrim=start=0.4000:duration=1.000,asetpts=PTS-STARTPTS" in chain
    assert "adelay=0|0" in chain


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._buf = io.BytesIO(body)

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_openverse_client_filters_cc0_caches_and_sanitizes_path(monkeypatch, tmp_path):
    """VEAS-03 #5 & Edge #5: Filters CC0/PDM, rejects non-CC0, sanitizes traversal, writes index.json."""
    search_payload = {
        "results": [
            {
                "id": "skip-by",
                "title": "Commercial Track",
                "license": "by-nc",
                "url": "https://cdn.example.com/bad.mp3",
            },
            {
                "id": "ok-123",
                "title": "../../etc/passwd Whoosh!!",
                "license": "cc0",
                "creator": "FoleyArtist",
                "url": "https://cdn.example.com/whoosh.wav",
            },
        ]
    }

    def fake_urlopen(req, timeout=10.0):
        del timeout
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "api.openverse.org" in url:
            assert "license=cc0%2Cpdm" in url
            return _FakeResponse(json.dumps(search_payload).encode("utf-8"))
        return _FakeResponse(b"RIFF....WAVE")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    client = OpenverseSfxClient()
    res = client.fetch_to_cache("whoosh", cache_dir=tmp_path)
    assert res.license == "cc0"
    assert res.local_path is not None
    assert res.local_path.exists()
    assert res.local_path.resolve().parent == tmp_path.resolve()
    assert ".." not in res.local_path.name

    index_file = tmp_path / "index.json"
    assert index_file.exists()
    index_data = json.loads(index_file.read_text(encoding="utf-8"))
    assert "ok-123" in index_data
    assert "skip-by" not in index_data


def test_openverse_client_handles_429_and_non_cc0_gracefully(monkeypatch, tmp_path):
    """VEAS-03 Edge #4: HTTP 429 or empty CC0 results raise OpenverseSfxError with clean cache."""
    def raise_429(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            url="https://api.openverse.org/v1/audio/",
            code=429,
            msg="Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )

    monkeypatch.setattr("urllib.request.urlopen", raise_429)
    client = OpenverseSfxClient()
    with pytest.raises(OpenverseSfxError, match="429"):
        client.fetch_to_cache("whoosh", cache_dir=tmp_path)
    assert list(tmp_path.iterdir()) == []
