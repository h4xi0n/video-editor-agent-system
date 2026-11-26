"""Unit tests for path sanitization, script offloading, and atomic file operations."""

from unittest.mock import patch

from veas.utils.atomic import atomic_replace
from veas.utils.paths import sanitize_ffmpeg_filter_path, write_filter_script


def test_sanitize_windows_drive_path():
    """Scenario 8: Windows drive colon escaping: C:\\assets\\lut.cube -> C\\:/assets/lut.cube."""
    raw = r"C:\assets\lut.cube"
    sanitized = sanitize_ffmpeg_filter_path(raw)
    assert sanitized == r"C\:/assets/lut.cube"


def test_sanitize_posix_path():
    """Scenario 9: POSIX path normalization: /opt/lut.cube remains /opt/lut.cube."""
    raw = "/opt/lut.cube"
    sanitized = sanitize_ffmpeg_filter_path(raw)
    assert sanitized == "/opt/lut.cube"


def test_sanitize_path_with_spaces():
    """Scenario 10: Paths containing whitespace: C:\\My Clips\\lut.cube -> 'C\\:/My Clips/lut.cube'."""
    raw = r"C:\My Clips\lut.cube"
    sanitized = sanitize_ffmpeg_filter_path(raw)
    assert sanitized == r"'C\:/My Clips/lut.cube'"


def test_write_filter_script_long(tmp_path):
    """Scenario 11: Script file writer: filter string > 4,000 characters written to temporary script file."""
    long_filter = "trim=0:1," * 500  # > 4500 characters
    assert len(long_filter) > 4000

    script_path = write_filter_script(long_filter, tmp_path)
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")
    assert content == long_filter


def test_atomic_replace_retry(tmp_path):
    """Scenario 15: Windows-safe atomic replace: replace file with retry loop on transient file lock."""
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("new content", encoding="utf-8")
    dst.write_text("old content", encoding="utf-8")

    attempts = 0

    def mock_replace(s, d):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise PermissionError("Simulated Windows file lock")

        # Real replace on 3rd attempt
        original_replace(s, d)

    import os

    original_replace = os.replace

    with patch("os.replace", side_effect=mock_replace):
        atomic_replace(src, dst, retries=5, delay=0.01)

    assert attempts == 3
    assert dst.read_text(encoding="utf-8") == "new content"
    assert not src.exists()
