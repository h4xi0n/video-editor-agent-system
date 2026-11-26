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
