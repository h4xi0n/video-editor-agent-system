"""Unit tests for subprocess streaming execution and progress parsing."""

from unittest.mock import MagicMock, patch

import pytest

from veas.engine.runner import (
    FFmpegExecutionError,
    execute_ffmpeg_stream,
    parse_progress_line,
)


def test_runner_progress_parsing():
    """Scenario 31: Streaming subprocess execution: parse frame=, fps=, time=, speed= from stderr."""
    sample_stderr_line = "frame=  120 fps= 59.8 q=28.0 size=    1024kB time=00:00:02.00 bitrate=4194.3kbits/s speed=1.00x"
    metrics = parse_progress_line(sample_stderr_line)
    assert metrics is not None
    assert metrics["frame"] == "120"
    assert metrics["fps"] == "59.8"
    assert metrics["time"] == "00:00:02.00"
    assert metrics["speed"] == "1.00x"

    # Test streaming execution callback
    mock_stderr_lines = [
        "ffmpeg version 6.0",
        "frame=   60 fps= 60.0 time=00:00:01.00 speed=1.00x",
        "frame=  120 fps= 59.9 time=00:00:02.00 speed=1.00x",
    ]
    parsed_records = []

    mock_proc = MagicMock()
    mock_proc.stderr = iter(mock_stderr_lines)
    mock_proc.returncode = 0
    mock_proc.wait.return_value = 0

    with patch("subprocess.Popen", return_value=mock_proc):
        ret = execute_ffmpeg_stream(
            ["-i", "dummy.mp4"], progress_callback=lambda m: parsed_records.append(m)
        )
        assert ret == 0
        assert len(parsed_records) == 2
        assert parsed_records[0]["frame"] == "60"
        assert parsed_records[1]["frame"] == "120"


def test_runner_failure_handling():
    """Scenario 32: FFmpeg execution failure: process exits with code 1; runner raises FFmpegExecutionError."""
    mock_stderr_lines = [
        "ffmpeg version 6.0",
        "Error while opening decoder for input stream #0:0 : Invalid data found",
    ]

    mock_proc = MagicMock()
    mock_proc.stderr = iter(mock_stderr_lines)
    mock_proc.returncode = 1
    mock_proc.wait.return_value = 1

    with patch("subprocess.Popen", return_value=mock_proc):
        with pytest.raises(FFmpegExecutionError) as exc:
            execute_ffmpeg_stream(["-i", "corrupt.mp4"])
        assert "exit code 1" in str(exc.value)
        assert "Invalid data found" in exc.value.stderr


def test_veas06_chunked_480_frame_encode_and_frame_mismatch(tmp_path) -> None:
    """VEAS-06 #6: 480-frame chunked encode splits chunks, concats, and checks frame count."""
    from veas.engine.runner import execute_chunked_encode

    inp = tmp_path / "src.mp4"
    out = tmp_path / "out.mp4"
    inp.write_bytes(b"fake")
    calls = []

    def fake_exec(cmd_args, **kwargs):
        calls.append(cmd_args)
        return 0

    with (
        patch("veas.engine.runner.execute_ffmpeg_stream", side_effect=fake_exec),
        patch("veas.engine.runner.probe_frame_count", return_value=1000),
    ):
        res = execute_chunked_encode(
            inp,
            out,
            vf_chain="format=yuv420p",
            total_frames=1000,
            fps=60.0,
            chunk_frames=480,
            scratch_dir=tmp_path / "chunks",
        )
        assert res == out
        # 3 chunks (480, 480, 40) + 1 concat mux = 4 calls
        assert len(calls) == 4
        assert (tmp_path / "chunks" / "concat_chunks.txt").is_file()

    with (
        patch("veas.engine.runner.execute_ffmpeg_stream", return_value=0),
        patch("veas.engine.runner.probe_frame_count", return_value=995),
    ):
        with pytest.raises(FFmpegExecutionError, match="frame-count mismatch"):
            execute_chunked_encode(
                inp,
                out,
                vf_chain="format=yuv420p",
                total_frames=1000,
                fps=60.0,
                scratch_dir=tmp_path / "chunks_bad",
            )


def test_write_video_rgb_ffmpeg_and_render_moderngl_pair(tmp_path) -> None:
    """VEAS-01 #5B: write_video_rgb_ffmpeg and render_moderngl_transition_pair assemble exact frame counts."""
    import types

    import numpy as np

    from veas.creative.transition_backends import BackendResult
    from veas.engine.runner import render_moderngl_transition_pair, write_video_rgb_ffmpeg

    seg_a_frames = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(10)]
    seg_b_frames = [np.full((8, 8, 3), 255, dtype=np.uint8) for _ in range(12)]
    shader_frames = [np.full((8, 8, 3), 127, dtype=np.uint8) for _ in range(4)]

    captured = {}

    def fake_run(cmd, input=b"", check=True):
        del check
        captured["cmd"] = cmd
        captured["bytes"] = input
        return types.SimpleNamespace(returncode=0)

    out_pair = tmp_path / "pair.mp4"
    with (
        patch("veas.engine.runner.read_video_rgb", side_effect=[seg_a_frames, seg_b_frames]),
        patch(
            "veas.engine.runner.ModernGLTransitionRenderer.render_transition_window",
            return_value=BackendResult(
                backend_used="moderngl_glsl",
                fallback_triggered=False,
                rendered_frames=shader_frames,
            ),
        ),
        patch("subprocess.run", side_effect=fake_run),
    ):
        res = render_moderngl_transition_pair(
            tmp_path / "a.mp4",
            tmp_path / "b.mp4",
            out_pair,
            preset="cross_zoom",
            d_frames=4,
            pair_offset_frames=6,
            pair_total_frames=18,
            width=8,
            height=8,
            fps=50.0,
        )

    assert res == out_pair
    cmd_str = " ".join(captured["cmd"])
    assert "-fps_mode cfr -frames:v 18" in cmd_str
    # 6 head (0) + 4 shader (127) + 8 tail (255) == 18 frames
    arr = np.frombuffer(captured["bytes"], dtype=np.uint8).reshape((18, 8, 8, 3))
    assert int(arr[:6].max()) == 0
    assert int(arr[6:10].min()) == 127 and int(arr[6:10].max()) == 127
    assert int(arr[10:].min()) == 255

    # Direct write_video_rgb_ffmpeg test
    with patch("subprocess.run", side_effect=fake_run):
        write_video_rgb_ffmpeg(seg_a_frames[:3], tmp_path / "direct.mp4", fps=50.0, width=8, height=8)
        assert "-frames:v 3" in " ".join(captured["cmd"])
