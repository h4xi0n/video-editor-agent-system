"""Genre classification and new-generation Reels/Shorts benchmark reviewer."""

from __future__ import annotations

import re
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

VideoGenre = Literal[
    "travel_vlog",
    "discussion_podcast",
    "tech_review",
    "fitness_action",
    "cooking_tutorial",
    "cinematic_broll",
    "general",
]

MetricStatus = Literal["optimal", "warning", "needs_improvement"]


class GenreClassification(BaseModel):
    """Result of automatic video genre/scenario classification."""

    genre: VideoGenre
    confidence: float = Field(ge=0.0, le=1.0)
    matched_signals: List[str] = Field(default_factory=list)


class ReelBenchmarkProfile(BaseModel):
    """New-generation Instagram Reels / YouTube Shorts benchmark for a genre."""

    genre: VideoGenre
    target_aspect_ratio: str = "9:16"
    ideal_avg_shot_duration_sec: Tuple[float, float]
    max_hook_duration_sec: float
    ideal_lufs_range: Tuple[float, float]
    min_caption_density_per_min: float
    ideal_motion_range: Tuple[float, float]


class VideoReviewMetrics(BaseModel):
    """Observed metrics and metadata for the user's assembled video."""

    avg_shot_duration_sec: float = Field(gt=0.0)
    hook_duration_sec: float = Field(ge=0.0)
    aspect_ratio: str = "9:16"
    loudness_lufs: float = -14.0
    caption_density_per_min: float = Field(default=0.0, ge=0.0)
    motion_mean: float = Field(default=5.0, ge=0.0)
    transcript: str = ""
    clip_names: List[str] = Field(default_factory=list)
    visual_cues: List[str] = Field(default_factory=list)
    speech_ratio: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class MetricDelta(BaseModel):
    """Comparison of a single metric against its genre benchmark."""

    metric: str
    actual: str
    benchmark_target: str
    delta: str
    status: MetricStatus
    score: float = Field(ge=0.0, le=100.0)
    recommendation: Optional[str] = None


class TrendBenchmarkReport(BaseModel):
    """Full genre-aware Reels/Shorts benchmark review report."""

    classification: GenreClassification
    benchmark: ReelBenchmarkProfile
    overall_score: float = Field(ge=0.0, le=100.0)
    deltas: List[MetricDelta] = Field(default_factory=list)
    actionable_feedback: List[str] = Field(default_factory=list)
    summary_markdown: str = ""


_GENRE_KEYWORDS: Dict[VideoGenre, Tuple[str, ...]] = {
    "travel_vlog": (
        "travel",
        "trip",
        "flight",
        "airport",
        "hotel",
        "beach",
        "mountain",
        "city",
        "explore",
        "vlog",
        "itinerary",
        "sunset",
        "street",
        "destination",
    ),
    "discussion_podcast": (
        "podcast",
        "interview",
        "episode",
        "host",
        "guest",
        "debate",
        "opinion",
        "discussion",
        "mic",
        "studio",
        "q&a",
        "conversation",
    ),
    "tech_review": (
        "review",
        "unboxing",
        "specs",
        "benchmark",
        "camera",
        "battery",
        "laptop",
        "phone",
        "gadget",
        "gpu",
        "cpu",
        "software",
        "sensor",
    ),
    "fitness_action": (
        "workout",
        "gym",
        "run",
        "sprint",
        "lift",
        "reps",
        "cardio",
        "training",
        "fitness",
        "hike",
        "surf",
        "skate",
        "crossfit",
        "hiit",
    ),
    "cooking_tutorial": (
        "recipe",
        "cook",
        "bake",
        "pan",
        "chop",
        "ingredients",
        "sauce",
        "kitchen",
        "taste",
        "chef",
        "boil",
        "fry",
        "simmer",
    ),
    "cinematic_broll": (
        "broll",
        "b-roll",
        "cinematic",
        "aerial",
        "drone",
        "timelapse",
        "slowmo",
        "montage",
        "landscape",
        "establishing",
        "anamorphic",
    ),
}

REEL_BENCHMARKS: Dict[VideoGenre, ReelBenchmarkProfile] = {
    "travel_vlog": ReelBenchmarkProfile(
        genre="travel_vlog",
        ideal_avg_shot_duration_sec=(1.2, 2.8),
        max_hook_duration_sec=1.8,
        ideal_lufs_range=(-11.0, -7.5),
        min_caption_density_per_min=10.0,
        ideal_motion_range=(6.0, 18.0),
    ),
    "discussion_podcast": ReelBenchmarkProfile(
        genre="discussion_podcast",
        ideal_avg_shot_duration_sec=(2.0, 4.5),
        max_hook_duration_sec=2.5,
        ideal_lufs_range=(-14.0, -10.0),
        min_caption_density_per_min=20.0,
        ideal_motion_range=(1.5, 6.5),
    ),
    "tech_review": ReelBenchmarkProfile(
        genre="tech_review",
        ideal_avg_shot_duration_sec=(1.6, 3.2),
        max_hook_duration_sec=2.0,
        ideal_lufs_range=(-12.5, -8.5),
        min_caption_density_per_min=15.0,
        ideal_motion_range=(3.0, 11.0),
    ),
    "fitness_action": ReelBenchmarkProfile(
        genre="fitness_action",
        ideal_avg_shot_duration_sec=(0.8, 2.0),
        max_hook_duration_sec=1.5,
        ideal_lufs_range=(-10.0, -7.0),
        min_caption_density_per_min=8.0,
        ideal_motion_range=(10.0, 25.0),
    ),
    "cooking_tutorial": ReelBenchmarkProfile(
        genre="cooking_tutorial",
        ideal_avg_shot_duration_sec=(1.0, 2.4),
        max_hook_duration_sec=1.8,
        ideal_lufs_range=(-11.5, -8.0),
        min_caption_density_per_min=12.0,
        ideal_motion_range=(4.0, 14.0),
    ),
    "cinematic_broll": ReelBenchmarkProfile(
        genre="cinematic_broll",
        ideal_avg_shot_duration_sec=(1.5, 3.2),
        max_hook_duration_sec=2.2,
        ideal_lufs_range=(-13.5, -9.5),
        min_caption_density_per_min=0.0,
        ideal_motion_range=(3.5, 12.0),
    ),
    "general": ReelBenchmarkProfile(
        genre="general",
        ideal_avg_shot_duration_sec=(1.4, 3.0),
        max_hook_duration_sec=2.0,
        ideal_lufs_range=(-12.0, -8.0),
        min_caption_density_per_min=10.0,
        ideal_motion_range=(4.0, 14.0),
    ),
}


def classify_video_genre(
    transcript: str = "",
    clip_names: Sequence[str] = (),
    visual_cues: Sequence[str] = (),
    avg_shot_duration_sec: Optional[float] = None,
    motion_mean: Optional[float] = None,
    speech_ratio: Optional[float] = None,
) -> GenreClassification:
    """Classify the video genre/scenario from transcript, clip names, and visual/audio cues."""
    corpus_parts = [transcript, " ".join(clip_names), " ".join(visual_cues)]
    corpus = " ".join(part for part in corpus_parts if part).lower()

    scores: Dict[VideoGenre, int] = {}
    matched: Dict[VideoGenre, List[str]] = {}
    for genre, keywords in _GENRE_KEYWORDS.items():
        hits = [kw for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", corpus)]
        if hits:
            scores[genre] = len(hits)
            matched[genre] = hits

    if scores:
        best_genre = max(scores, key=lambda g: scores[g])
        best_hits = scores[best_genre]
        total_hits = sum(scores.values())
        confidence = min(0.95, 0.5 + 0.1 * best_hits + 0.15 * (best_hits / max(total_hits, 1)))
        return GenreClassification(
            genre=best_genre,
            confidence=round(confidence, 2),
            matched_signals=matched[best_genre],
        )

    # Heuristic fallback when no explicit keywords are present
    if speech_ratio is not None and speech_ratio >= 0.65:
        return GenreClassification(
            genre="discussion_podcast",
            confidence=0.6,
            matched_signals=["high_speech_ratio"],
        )
    if avg_shot_duration_sec is not None and motion_mean is not None:
        if avg_shot_duration_sec < 1.8 and motion_mean > 12.0:
            return GenreClassification(
                genre="fitness_action",
                confidence=0.58,
                matched_signals=["fast_cuts_high_motion"],
            )
    if speech_ratio is not None and speech_ratio <= 0.15:
        return GenreClassification(
            genre="cinematic_broll",
            confidence=0.55,
            matched_signals=["low_speech_ratio"],
        )

    return GenreClassification(genre="general", confidence=0.5, matched_signals=["default_fallback"])


def _score_range(
    value: float,
    low: float,
    high: float,
    tolerance: float,
) -> Tuple[float, MetricStatus]:
    """Score a scalar against an ideal [low, high] range with linear falloff."""
    if low <= value <= high:
        return 100.0, "optimal"
    dist = (low - value) if value < low else (value - high)
    score = max(0.0, 100.0 - (dist / max(tolerance, 1e-6)) * 60.0)
    status: MetricStatus = "warning" if score >= 65.0 else "needs_improvement"
    return round(score, 1), status


class TrendBenchmarkReviewer:
    """Compares a video's metrics against new-generation Reels/Shorts genre benchmarks."""

    def __init__(self, benchmarks: Optional[Dict[VideoGenre, ReelBenchmarkProfile]] = None) -> None:
        self.benchmarks = benchmarks or REEL_BENCHMARKS

    def evaluate(
        self,
        metrics: VideoReviewMetrics,
        genre: Optional[VideoGenre] = None,
    ) -> TrendBenchmarkReport:
        """Classify genre (unless overridden) and compare against Reels/Shorts benchmarks."""
        if genre is not None:
            classification = GenreClassification(
                genre=genre, confidence=1.0, matched_signals=["explicit_override"]
            )
        else:
            classification = classify_video_genre(
                transcript=metrics.transcript,
                clip_names=metrics.clip_names,
                visual_cues=metrics.visual_cues,
                avg_shot_duration_sec=metrics.avg_shot_duration_sec,
                motion_mean=metrics.motion_mean,
                speech_ratio=metrics.speech_ratio,
            )

        bench = self.benchmarks[classification.genre]
        deltas: List[MetricDelta] = []
        recommendations: List[str] = []

        # 1. Pacing / Cut Rate
        p_low, p_high = bench.ideal_avg_shot_duration_sec
        p_score, p_status = _score_range(metrics.avg_shot_duration_sec, p_low, p_high, tolerance=2.0)
        p_delta = (
            "0.0s (in range)"
            if p_status == "optimal"
            else (
                f"{metrics.avg_shot_duration_sec - p_high:+.2f}s slower"
                if metrics.avg_shot_duration_sec > p_high
                else f"{metrics.avg_shot_duration_sec - p_low:+.2f}s faster"
            )
        )
        p_rec = (
            None
            if p_status == "optimal"
            else (
                f"Tighten average shot duration from {metrics.avg_shot_duration_sec:.2f}s "
                f"to {p_low:.1f}-{p_high:.1f}s for {classification.genre} Reels."
            )
        )
        deltas.append(
            MetricDelta(
                metric="pacing_avg_shot_sec",
                actual=f"{metrics.avg_shot_duration_sec:.2f}s",
                benchmark_target=f"{p_low:.1f}-{p_high:.1f}s",
                delta=p_delta,
                status=p_status,
                score=p_score,
                recommendation=p_rec,
            )
        )
        if p_rec:
            recommendations.append(p_rec)

        # 2. Hook Duration (first 1.5-3s)
        if metrics.hook_duration_sec <= bench.max_hook_duration_sec:
            h_score, h_status = 100.0, "optimal"
            h_delta = "0.0s (on target)"
            h_rec = None
        else:
            over = metrics.hook_duration_sec - bench.max_hook_duration_sec
            h_score = round(max(0.0, 100.0 - over * 35.0), 1)
            h_status = "warning" if h_score >= 65.0 else "needs_improvement"
            h_delta = f"+{over:.2f}s too long"
            h_rec = (
                f"Shorten opening hook from {metrics.hook_duration_sec:.2f}s to "
                f"<= {bench.max_hook_duration_sec:.1f}s to prevent early drop-off."
            )
            recommendations.append(h_rec)
        deltas.append(
            MetricDelta(
                metric="hook_duration_sec",
                actual=f"{metrics.hook_duration_sec:.2f}s",
                benchmark_target=f"<= {bench.max_hook_duration_sec:.1f}s",
                delta=h_delta,
                status=h_status,
                score=h_score,
                recommendation=h_rec,
            )
        )

        # 3. Aspect Ratio (9:16)
        ar_ok = metrics.aspect_ratio.strip() == bench.target_aspect_ratio
        ar_score = 100.0 if ar_ok else 35.0
        ar_status: MetricStatus = "optimal" if ar_ok else "needs_improvement"
        ar_rec = (
            None
            if ar_ok
            else f"Reframe from {metrics.aspect_ratio} to {bench.target_aspect_ratio} vertical for Reels/Shorts."
        )
        if ar_rec:
            recommendations.append(ar_rec)
        deltas.append(
            MetricDelta(
                metric="aspect_ratio",
                actual=metrics.aspect_ratio,
                benchmark_target=bench.target_aspect_ratio,
                delta="match" if ar_ok else f"{metrics.aspect_ratio} != {bench.target_aspect_ratio}",
                status=ar_status,
                score=ar_score,
                recommendation=ar_rec,
            )
        )

        # 4. Loudness (LUFS)
        l_low, l_high = bench.ideal_lufs_range
        l_score, l_status = _score_range(metrics.loudness_lufs, l_low, l_high, tolerance=5.0)
        l_delta = (
            "0.0 LUFS (in range)"
            if l_status == "optimal"
            else (
                f"{metrics.loudness_lufs - l_low:+.1f} LUFS"
                if metrics.loudness_lufs < l_low
                else f"{metrics.loudness_lufs - l_high:+.1f} LUFS"
            )
        )
        l_rec = (
            None
            if l_status == "optimal"
            else (
                f"Adjust integrated loudness from {metrics.loudness_lufs:.1f} LUFS "
                f"to {l_low:.1f}..{l_high:.1f} LUFS."
            )
        )
        if l_rec:
            recommendations.append(l_rec)
        deltas.append(
            MetricDelta(
                metric="loudness_lufs",
                actual=f"{metrics.loudness_lufs:.1f} LUFS",
                benchmark_target=f"{l_low:.1f} to {l_high:.1f} LUFS",
                delta=l_delta,
                status=l_status,
                score=l_score,
                recommendation=l_rec,
            )
        )

        # 5. Caption / Motion-Text Density
        if metrics.caption_density_per_min >= bench.min_caption_density_per_min:
            c_score, c_status = 100.0, "optimal"
            c_delta = "on target"
            c_rec = None
        else:
            deficit = bench.min_caption_density_per_min - metrics.caption_density_per_min
            c_score = round(max(0.0, 100.0 - (deficit / max(bench.min_caption_density_per_min, 1.0)) * 70.0), 1)
            c_status = "warning" if c_score >= 65.0 else "needs_improvement"
            c_delta = f"-{deficit:.1f}/min"
            c_rec = (
                f"Increase kinetic caption density from {metrics.caption_density_per_min:.1f}/min "
                f"to >= {bench.min_caption_density_per_min:.0f}/min."
            )
            recommendations.append(c_rec)
        deltas.append(
            MetricDelta(
                metric="caption_density_per_min",
                actual=f"{metrics.caption_density_per_min:.1f}/min",
                benchmark_target=f">= {bench.min_caption_density_per_min:.0f}/min",
                delta=c_delta,
                status=c_status,
                score=c_score,
                recommendation=c_rec,
            )
        )

        # 6. Visual Energy / Motion
        m_low, m_high = bench.ideal_motion_range
        m_score, m_status = _score_range(metrics.motion_mean, m_low, m_high, tolerance=6.0)
        m_delta = (
            "in range"
            if m_status == "optimal"
            else (
                f"{metrics.motion_mean - m_low:+.1f} motion"
                if metrics.motion_mean < m_low
                else f"{metrics.motion_mean - m_high:+.1f} motion"
            )
        )
        m_rec = (
            None
            if m_status == "optimal"
            else (
                f"Adjust visual motion energy ({metrics.motion_mean:.1f}) toward "
                f"{m_low:.1f}-{m_high:.1f} via dynamic cuts, speed ramps, or camera motion."
            )
        )
        if m_rec:
            recommendations.append(m_rec)
        deltas.append(
            MetricDelta(
                metric="visual_motion_energy",
                actual=f"{metrics.motion_mean:.1f}",
                benchmark_target=f"{m_low:.1f}-{m_high:.1f}",
                delta=m_delta,
                status=m_status,
                score=m_score,
                recommendation=m_rec,
            )
        )

        overall_score = round(sum(d.score for d in deltas) / len(deltas), 1)
        summary_lines = [
            f"### Reels/Shorts Benchmark Review ({classification.genre}, confidence={classification.confidence:.2f})",
            f"- **Overall Trend Score**: {overall_score:.1f}/100",
        ]
        for d in deltas:
            summary_lines.append(
                f"- **{d.metric}**: {d.actual} vs {d.benchmark_target} ({d.delta}) -> `{d.status}`"
            )
        if recommendations:
            summary_lines.append("- **Actionable Feedback**:")
            for rec in recommendations:
                summary_lines.append(f"  - {rec}")

        return TrendBenchmarkReport(
            classification=classification,
            benchmark=bench,
            overall_score=overall_score,
            deltas=deltas,
            actionable_feedback=recommendations,
            summary_markdown="\n".join(summary_lines),
        )
