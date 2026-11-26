"""Unit tests for disk headroom assertions and render output size estimation."""

from collections import namedtuple
from unittest.mock import patch

import pytest

from veas.utils.headroom import (
    InsufficientDiskSpaceError,
    check_disk_headroom,
    estimate_render_size,
)

DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])


def test_headroom_sufficient(tmp_path):
    """Scenario 12: Sufficient disk headroom: 100 GB available, estimated 10 GB with 2.5x multiplier -> returns True."""
    # 100 GB free, estimated 10 GB -> required 25 GB <= 100 GB
    mock_usage = DiskUsage(total=500 * (1024**3), used=400 * (1024**3), free=100 * (1024**3))
    estimated_bytes = 10 * (1024**3)

    with patch("shutil.disk_usage", return_value=mock_usage):
        result = check_disk_headroom(tmp_path, estimated_bytes=estimated_bytes, multiplier=2.5)
        assert result is True


def test_headroom_insufficient(tmp_path):
    """Scenario 13: Insufficient disk headroom: 5 GB available, estimated 10 GB with 2.5x multiplier -> raises InsufficientDiskSpaceError."""
    # 5 GB free, estimated 10 GB -> required 25 GB > 5 GB free
    mock_usage = DiskUsage(total=500 * (1024**3), used=495 * (1024**3), free=5 * (1024**3))
    estimated_bytes = 10 * (1024**3)

    with patch("shutil.disk_usage", return_value=mock_usage):
        with pytest.raises(InsufficientDiskSpaceError) as exc:
            check_disk_headroom(tmp_path, estimated_bytes=estimated_bytes, multiplier=2.5)
        assert "Insufficient disk space" in str(exc.value)


def test_estimate_render_size():
    """Scenario 14: Render size estimation math: verify byte calculation for given duration and bitrate."""
    # 60 seconds at 8000 kbps:
    # 8000 kbps = 8,000,000 bits/sec = 1,000,000 bytes/sec
    # 60 * 1,000,000 = 60,000,000 bytes
    est_bytes = estimate_render_size(duration_sec=60.0, bitrate_kbps=8000)
    assert est_bytes == 60_000_000

    # 10 seconds at 16000 kbps:
    # 16000 kbps = 2,000,000 bytes/sec
    # 10 * 2,000,000 = 20,000,000 bytes
    est_bytes2 = estimate_render_size(duration_sec=10.0, bitrate_kbps=16000)
    assert est_bytes2 == 20_000_000
