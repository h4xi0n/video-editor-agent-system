"""Tests for word-level kinetic ASS karaoke subtitles."""

from pathlib import Path

from veas.creative.text_renderer import (
    AssKaraokeStyle,
    WordTimestamp,
    format_ass_timestamp,
    generate_karaoke_ass,
)


def test_format_ass_timestamp() -> None:
    assert format_ass_timestamp(0.0) == "0:00:00.00"
    assert format_ass_timestamp(65.5) == "0:01:05.50"
    assert format_ass_timestamp(3661.25) == "1:01:01.25"


def test_generate_karaoke_ass(tmp_path: Path) -> None:
    words = [
        WordTimestamp(word="Hello", start_s=0.0, end_s=0.5),
        WordTimestamp(word="world", start_s=0.5, end_s=1.2),
        WordTimestamp(word="today", start_s=1.2, end_s=1.8),
    ]
    style = AssKaraokeStyle(max_words_per_line=2, font_name="Inter")
    out_ass = tmp_path / "subs.ass"
    ass = generate_karaoke_ass(words, style=style, output_path=out_ass)

    assert out_ass.exists()
    assert "[Script Info]" in ass
    assert "[V4+ Styles]" in ass
    assert "[Events]" in ass
    assert "{\\kf50}Hello {\\kf70}world" in ass
    assert "{\\kf60}today" in ass
    assert ass.count("Dialogue:") == 2
