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


def test_ffmpeg8_lavfi_compatibility_expressions() -> None:
    """VEAS-01 #2A: FFmpeg 8 compatible static filter cutoffs and :eval=frame volume envelopes."""
    engine = SfxEngine()

    whip = engine.build_lavfi_input_args(
        TransitionSfxSpec(preset="whoosh_whip", duration_sec=0.28), sample_rate=48000
    )
    assert "bandpass=f=1400:w=800" in whip[3]
    assert ":eval=frame" in whip[3]

    riser = engine.build_lavfi_input_args(
        TransitionSfxSpec(preset="riser", duration_sec=1.20), sample_rate=48000
    )
    assert "highpass=f=180,lowpass=f=3600" in riser[3]
    assert ":eval=frame" in riser[3]

    soft = engine.build_lavfi_input_args(
        TransitionSfxSpec(preset="whoosh_soft", duration_sec=0.50), sample_rate=48000
    )
    assert ":eval=frame" in soft[3]

    shimmer = engine.build_lavfi_input_args(
        TransitionSfxSpec(preset="flare_shimmer", duration_sec=0.70), sample_rate=48000
    )
    assert ":eval=frame" in shimmer[3]


def test_soft_limit_pcm_and_measure_ebur128(monkeypatch) -> None:
    """VEAS-01 #2A: soft_limit_pcm enforces < -1.0 dBFS ceiling; measure_pcm_ebur128 parses summary."""
    import types

    import numpy as np

    from veas.creative.sfx_engine import measure_pcm_ebur128, soft_limit_pcm

    hot = np.full((100, 2), 2.5, dtype=np.float32)
    limited = soft_limit_pcm(hot, limit_dbfs=-1.0)
    ceiling = float(10.0 ** (-1.0 / 20.0))
    assert float(np.abs(limited).max()) < ceiling

    fake_out = (
        b"Summary:\n  Integrated loudness:\n    I: -16.4 LUFS\n"
        b"  Loudness range:\n    LRA: 4.1 LU\n  True peak:\n    Peak: -2.0 dBFS\n"
    )
    monkeypatch.setattr(
        "subprocess.run",
        lambda *_a, **_kw: types.SimpleNamespace(returncode=0, stdout=fake_out),
    )
    lufs, tp, lra = measure_pcm_ebur128(np.zeros((480, 2), dtype=np.float32))
    assert lufs == pytest.approx(-16.4)
    assert tp == pytest.approx(-2.0)
    assert lra == pytest.approx(4.1)


def test_mix_sfx_offline_sample_exact_and_two_pass_lufs(monkeypatch, tmp_path: Path) -> None:
    """VEAS-01 #2A: Offline float32 mixer places SFX at exact samples, head-trims negative anchors, and scales LUFS."""
    import types

    import numpy as np

    sr = 1000
    base_pcm = np.zeros((2000, 2), dtype=np.float32)
    sfx_pcm = np.ones((200, 2), dtype=np.float32)

    def fake_decode(input_args, *, sample_rate=48000, ffmpeg_bin=None):
        del sample_rate, ffmpeg_bin
        if input_args == ["-i", "base.m4a"]:
            return base_pcm.copy()
        return sfx_pcm.copy()

    lufs_calls = [-20.0, -14.2]  # triggers 2nd fine-tune pass (| -14.2 - (-14.0) | > 0.05)
    written_pcm = {}

    def fake_measure(pcm, *, sample_rate=48000, ffmpeg_bin=None):
        del pcm, sample_rate, ffmpeg_bin
        return (lufs_calls.pop(0), -3.0, 4.0)

    def fake_run(cmd, input=b"", check=True):
        del check
        written_pcm["bytes"] = input
        Path(cmd[-1]).write_bytes(b"RIFF_WAV")
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr("veas.creative.sfx_engine.decode_pcm_f32", fake_decode)
    monkeypatch.setattr("veas.creative.sfx_engine.measure_pcm_ebur128", fake_measure)
    monkeypatch.setattr("subprocess.run", fake_run)

    # Directive 1: midpoint = 1.0 + 0.2/2 = 1.1s, peak_offset = 0.1s -> anchor = 1.0s (sample 1000)
    d_mid = TransitionDirective(
        from_segment_id="s0",
        to_segment_id="s1",
        duration_sec=0.2,
        offset_sec=1.0,
        sfx=TransitionSfxSpec(preset="whoosh_whip", duration_sec=0.2, peak_offset_sec=0.1, gain_db=0.0),
    )
    # Directive 2: midpoint = 0.0 + 0.1/2 = 0.05s, peak_offset = 0.10s -> anchor = -0.05s (trim 50 samples, start=0)
    d_early = TransitionDirective(
        from_segment_id="s1",
        to_segment_id="s2",
        duration_sec=0.1,
        offset_sec=0.0,
        sfx=TransitionSfxSpec(preset="riser", duration_sec=0.2, peak_offset_sec=0.10, gain_db=0.0),
    )

    out_wav = tmp_path / "mixed.wav"
    res = SfxEngine().mix_sfx_offline(
        Path("base.m4a"),
        [d_mid, d_early],
        out_wav,
        total_duration_sec=2.0,
        sample_rate=sr,
        target_lufs=-14.0,
    )
    assert res == out_wav
    assert out_wav.exists()
    arr = np.frombuffer(written_pcm["bytes"], dtype=np.float32).reshape(-1, 2)
    assert arr.shape == (2000, 2)
    # Head-trimmed early SFX occupies [0, 150)
    assert float(arr[0, 0]) > 0.0
    assert float(arr[150, 0]) == pytest.approx(0.0)
    # Mid SFX placed cleanly at sample 1000..1200
    assert float(arr[999, 0]) == pytest.approx(0.0)
    assert float(arr[1000, 0]) > 0.0
    assert float(arr[1199, 0]) > 0.0
    assert float(arr[1200, 0]) == pytest.approx(0.0)
