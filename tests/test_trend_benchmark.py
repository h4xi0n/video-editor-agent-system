"""Unit tests for genre classification and Reels/Shorts trend benchmark reviewer."""

from __future__ import annotations

import pytest

from veas.creative.trend_benchmark import (
    REEL_BENCHMARKS,
    TrendBenchmarkReviewer,
    VideoReviewMetrics,
    classify_video_genre,
)


@pytest.mark.parametrize(
    ("transcript", "clip_names", "visual_cues", "expected_genre"),
    [
        ("Welcome back to our travel vlog from Tokyo", ["airport_arrival.mp4"], ["sunset"], "travel_vlog"),
        ("In this podcast episode our guest shares", ["studio_mic_a.mp4"], ["interview"], "discussion_podcast"),
        ("Full camera and battery benchmark review", ["unboxing_phone.mp4"], ["specs"], "tech_review"),
        ("Morning HIIT workout and sprint training", ["gym_reps.mp4"], ["cardio"], "fitness_action"),
        ("How to cook garlic pasta sauce in one pan", ["kitchen_chop.mp4"], ["recipe"], "cooking_tutorial"),
        ("Aerial drone montage over mountains", ["broll_drone_01.mp4"], ["timelapse"], "cinematic_broll"),
    ],
)
def test_classify_video_genre_keywords(
    transcript: str,
    clip_names: list[str],
    visual_cues: list[str],
    expected_genre: str,
) -> None:
    result = classify_video_genre(
        transcript=transcript,
        clip_names=clip_names,
        visual_cues=visual_cues,
    )
    assert result.genre == expected_genre
    assert result.confidence > 0.5
    assert len(result.matched_signals) >= 1


def test_classify_video_genre_fallbacks() -> None:
    podcast = classify_video_genre(speech_ratio=0.8)
    assert podcast.genre == "discussion_podcast"

    fitness = classify_video_genre(avg_shot_duration_sec=1.2, motion_mean=15.0)
    assert fitness.genre == "fitness_action"

    broll = classify_video_genre(speech_ratio=0.05)
    assert broll.genre == "cinematic_broll"

    general = classify_video_genre()
    assert general.genre == "general"


def test_trend_benchmark_reviewer_optimal_travel_reel() -> None:
    reviewer = TrendBenchmarkReviewer()
    bench = REEL_BENCHMARKS["travel_vlog"]
    metrics = VideoReviewMetrics(
        avg_shot_duration_sec=1.8,
        hook_duration_sec=1.4,
        aspect_ratio="9:16",
        loudness_lufs=-9.0,
        caption_density_per_min=14.0,
        motion_mean=11.0,
        transcript="Exploring the beach and street food on our trip",
    )
    report = reviewer.evaluate(metrics)
    assert report.classification.genre == "travel_vlog"
    assert report.benchmark == bench
    assert report.overall_score == 100.0
    assert report.actionable_feedback == []
    assert all(d.status == "optimal" for d in report.deltas)
    assert "Overall Trend Score" in report.summary_markdown


def test_trend_benchmark_reviewer_flags_slow_16_9_video() -> None:
    reviewer = TrendBenchmarkReviewer()
    metrics = VideoReviewMetrics(
        avg_shot_duration_sec=5.5,
        hook_duration_sec=4.2,
        aspect_ratio="16:9",
        loudness_lufs=-18.0,
        caption_density_per_min=0.0,
        motion_mean=2.0,
        transcript="Unboxing the new laptop and testing GPU benchmark",
    )
    report = reviewer.evaluate(metrics)
    assert report.classification.genre == "tech_review"
    assert report.overall_score < 60.0
    assert len(report.actionable_feedback) >= 4
    joined = " ".join(report.actionable_feedback)
    assert "9:16" in joined
    assert "hook" in joined.lower()
    assert "LUFS" in joined
