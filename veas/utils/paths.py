"""Path sanitization, Windows drive escaping, and FFmpeg filter script utilities."""

import re
import uuid
from pathlib import Path


def sanitize_ffmpeg_filter_path(raw_path: str | Path) -> str:
    """Sanitize file paths for safe inclusion in FFmpeg filtergraphs.

    On Windows:
    - Normalizes backslashes to forward slashes to prevent escape sequence misinterpretation.
    - Escapes drive colons (e.g. C:/path -> C\\:/path). In FFmpeg filter syntax (e.g.
      movie=C\\:/path or subtitles=C\\:/path.srt), the colon ':' is a reserved option
      delimiter and filter separator. Without escaping, FFmpeg's parser interprets the
      single drive letter (e.g. 'C') as an option name and fails with 'Invalid argument'.
    - Wraps in single quotes if path contains spaces (and escapes internal single quotes)
      to satisfy FFmpeg filtergraph argument parser tokenization rules.
    """
    path_str = str(raw_path).replace("\\", "/")

    # Escape drive colon if present (e.g., C:/ -> C\:/)
    # Match Windows drive letter: C:/ or D:/ etc.
    if re.match(r"^[a-zA-Z]:/", path_str):
        drive = path_str[0]
        rest = path_str[2:]  # after colon
        path_str = f"{drive}\\:{rest}"

    # Escape any single quotes inside the path for FFmpeg filter syntax
    escaped_quotes = path_str.replace("'", r"\'")

    # If the path contains spaces or special characters, wrap in single quotes
    if " " in escaped_quotes:
        return f"'{escaped_quotes}'"

    return path_str


def write_filter_script(filter_string: str, scratch_dir: Path) -> Path:
    """Write large filtergraph strings to a temporary script file to prevent command line overflow.

    Windows cmd.exe enforces an 8,191-character command line limit, and the Windows
    CreateProcess API limits command strings to 32,767 characters. Multi-segment concatenation,
    dense 3D LUT paths, and subtitle style directives easily breach these OS limits.
    Offloading to a UTF-8 encoded .filter script passed via FFmpeg's `-filter_complex_script`
    prevents argument truncation and shell interpolation failures.
    """
    scratch_dir.mkdir(parents=True, exist_ok=True)
    unique_id = uuid.uuid4().hex[:8]
    script_path = scratch_dir / f"filter_{unique_id}.filter"
    script_path.write_text(filter_string, encoding="utf-8")
    return script_path
