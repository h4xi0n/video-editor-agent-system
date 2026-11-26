"""Atomic file operations and directory management with Windows lock retries."""

import os
import time
from pathlib import Path


def atomic_replace(src: Path, dst: Path, retries: int = 5, delay: float = 0.2) -> None:
    """Safely replace dst with src using atomic rename with retries for Windows file locks.

    On POSIX filesystems, rename(2) / os.replace provides immediate atomic replacement
    even if another process holds an open file descriptor. On Windows NTFS/ReFS, os.replace
    requires exclusive sharing mode; transient file locks held by background processes
    (e.g., Windows Search Indexer, Windows Defender antivirus, or shell preview handlers)
    cause immediate PermissionError (WinError 5) or OSError (WinError 32: sharing violation).

    This function employs exponential backoff retries (`delay * (2**attempt)`) to absorb
    transient Windows lock contentions before propagating failures.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_err = None

    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except (PermissionError, OSError) as exc:
            last_err = exc
            time.sleep(delay * (2**attempt))

    # Final attempt or raise last error
    if last_err is not None:
        raise last_err


def ensure_directory(dir_path: Path) -> Path:
    """Ensure directory exists and return resolved Path."""
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path
