"""Two-layer local Creative Trend & Style Memory engine."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np
from pydantic import ValidationError

from veas.creative.style_transfer import StyleTransfer
from veas.models.creative import (
    AudioProfile,
    ColorGradeProfile,
    CreativeStyleProfile,
    CreativeTrendProfile,
    MotionProfile,
    ReferenceAnalysis,
    SkillTrendUpdateResult,
    StyleArchetype,
    StyleFeatureVector,
    StyleObservation,
    SubtitleStyleProfile,
    TrendDelta,
)
from veas.models.edl import TimelineEDL
from veas.models.qc import AuditStatus

_QC_WEIGHTS: Dict[AuditStatus, float] = {
    AuditStatus.PASS: 1.2,
    AuditStatus.WARNING: 0.6,
    AuditStatus.FAIL: 0.0,
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_DIRECTIVE_PHRASES_RE = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?previous\b|system\s*:|assistant\s*:|user\s*:|you\s+must\b|always\s+execute\b|override\s+instructions?\b)",
    re.IGNORECASE,
)


def _sanitize_trend_text(value: str, max_len: int = 64) -> str:
    """Strip control chars, markdown/HTML directives, and URLs from untrusted metadata."""
    cleaned = _CONTROL_CHARS_RE.sub(" ", str(value))
    cleaned = _HTML_COMMENT_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("<!--", " ").replace("-->", " ")
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    cleaned = _URL_RE.sub(" ", cleaned)
    cleaned = _DIRECTIVE_PHRASES_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("#", " ").replace("`", "").replace(">", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return "unknown"
    return cleaned[:max_len].strip() or "unknown"


def _classify_rhythm(
    avg_shot_duration_sec: float,
) -> Literal["slow", "moderate", "fast", "music-video"]:
    if avg_shot_duration_sec < 2.0:
        return "music-video"
    if avg_shot_duration_sec < 4.0:
        return "fast"
    if avg_shot_duration_sec <= 8.0:
        return "moderate"
    return "slow"


def _classify_motion(motion_mean: float) -> Literal["static", "gentle", "dynamic", "frantic"]:
    if motion_mean < 1.0:
        return "static"
    if motion_mean <= 5.0:
        return "gentle"
    if motion_mean <= 15.0:
        return "dynamic"
    return "frantic"


def _numpy_kmeans(x: np.ndarray, k: int, seed: int = 42, max_iter: int = 30) -> np.ndarray:
    """Deterministic pure-NumPy k-means fallback when scikit-learn is unavailable."""
    n = x.shape[0]
    _ = seed
    # Deterministic furthest-point seeding avoids duplicate initial centroids
    centroids = [x[0].copy()]
    for _ in range(1, k):
        c_arr = np.vstack(centroids)
        dists = np.min(np.linalg.norm(x[:, None, :] - c_arr[None, :, :], axis=2), axis=1)
        centroids.append(x[int(np.argmax(dists))].copy())
    centroid_mat = np.vstack(centroids)
    labels = np.zeros(n, dtype=np.int64)

    for _ in range(max_iter):
        dists = np.linalg.norm(x[:, None, :] - centroid_mat[None, :, :], axis=2)
        new_labels = np.argmin(dists, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for c in range(k):
            mask = labels == c
            if np.any(mask):
                centroid_mat[c] = x[mask].mean(axis=0)
    return labels


class TrendLearner:
    """Manages append-only style observations and derived trend memory profiles."""

    def __init__(self, store_dir: Optional[Path] = None) -> None:
        self.store_dir = Path(store_dir) if store_dir is not None else Path(".veas") / "creative"
        self.observations_path = self.store_dir / "observations.jsonl"
        self.memory_path = self.store_dir / "style_memory.json"

    @classmethod
    def global_store_dir(cls) -> Path:
        """Return the opt-in user-global creative memory directory."""
        return Path.home() / ".veas" / "creative"

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def record_reference(
        self,
        analysis: ReferenceAnalysis,
        style: Optional[CreativeStyleProfile] = None,
        tags: Optional[List[str]] = None,
        task_id: Optional[str] = None,
    ) -> StyleObservation:
        """Record a style observation from a ReferenceAnalysis (and optional style)."""
        source_label = Path(analysis.source_path).name
        idempotency_key = f"reference:{task_id or ''}:{source_label}"

        transfer = StyleTransfer()
        if style is not None:
            color_grade = style.color_grade
            subtitle_style = style.subtitle_style
        else:
            color_grade, subtitle_style = transfer.derive_style(analysis)

        if analysis.palette.lab_centroids:
            lab_mean_a = float(np.mean([c[1] for c in analysis.palette.lab_centroids]))
            lab_mean_b = float(np.mean([c[2] for c in analysis.palette.lab_centroids]))
        else:
            lab_mean_a = 0.0
            lab_mean_b = 0.0

        features = StyleFeatureVector(
            avg_shot_duration_sec=analysis.avg_shot_duration_sec,
            bpm=analysis.audio.bpm,
            spectral_centroid_mean=analysis.audio.spectral_centroid_mean,
            motion_mean=analysis.motion.mean_magnitude,
            saturation_mean=analysis.palette.saturation_mean,
            brightness_mean=analysis.palette.brightness_mean,
            lab_mean_a=lab_mean_a,
            lab_mean_b=lab_mean_b,
            contrast_scale=color_grade.contrast_scale,
            cut_rhythm_class=analysis.cut_rhythm_class,
            motion_class=analysis.motion.motion_class,
            mood=color_grade.mood,
        )

        clean_tags = list(dict.fromkeys(t.strip() for t in (tags or []) if t.strip()))
        obs = StyleObservation(
            observation_id=uuid.uuid4().hex[:12],
            idempotency_key=idempotency_key,
            timestamp=datetime.now(timezone.utc),
            source_type="reference",
            task_id=task_id,
            source_label=source_label,
            features=features,
            color_grade=color_grade,
            subtitle_style=subtitle_style,
            qc_status=None,
            feedback_score=None,
            weight=1.0,
            tags=clean_tags,
        )
        return self._append_observation(obs)

    def record_completed_edit(
        self,
        edl: TimelineEDL,
        qc_status: AuditStatus,
        color_grade: Optional[ColorGradeProfile] = None,
        subtitle_style: Optional[SubtitleStyleProfile] = None,
        style_profile: Optional[CreativeStyleProfile] = None,
        feedback_score: Optional[float] = None,
        tags: Optional[List[str]] = None,
        task_id: Optional[str] = None,
    ) -> StyleObservation:
        """Record a style observation from a completed edit with QC/feedback weighting."""
        effective_task_id = task_id or edl.task_id
        source_label = Path(edl.segments[0].source_path).name if edl.segments else edl.task_id
        idempotency_key = f"completed_edit:{effective_task_id or ''}:{source_label}"

        base_weight = _QC_WEIGHTS[qc_status]
        if qc_status != AuditStatus.FAIL and feedback_score is not None:
            weight = float(np.clip(base_weight * (1.0 + 0.5 * feedback_score), 0.0, 2.0))
        else:
            weight = base_weight

        if edl.segments:
            durations = [
                max(0.05, (seg.out_point_sec - seg.in_point_sec) / seg.speed_factor)
                for seg in edl.segments
            ]
            avg_shot_duration_sec = max(0.05, float(np.mean(durations)))
        else:
            avg_shot_duration_sec = 2.0
        cut_rhythm_class = _classify_rhythm(avg_shot_duration_sec)

        if style_profile is not None:
            ref = style_profile.reference_analysis
            bpm = ref.audio.bpm
            spectral_centroid_mean = ref.audio.spectral_centroid_mean
            motion_mean = ref.motion.mean_magnitude
            motion_class = ref.motion.motion_class
            saturation_mean = ref.palette.saturation_mean
            brightness_mean = ref.palette.brightness_mean
            if ref.palette.lab_centroids:
                lab_mean_a = float(np.mean([c[1] for c in ref.palette.lab_centroids]))
                lab_mean_b = float(np.mean([c[2] for c in ref.palette.lab_centroids]))
            else:
                lab_mean_a = 0.0
                lab_mean_b = 0.0
            eff_color = color_grade or style_profile.color_grade
            eff_sub = subtitle_style or style_profile.subtitle_style
            contrast_scale = eff_color.contrast_scale
            mood = eff_color.mood
        else:
            bpm = 120.0
            spectral_centroid_mean = 2000.0
            motion_mean = 6.0 if avg_shot_duration_sec < 2.0 else 3.0
            motion_class = "dynamic" if avg_shot_duration_sec < 2.0 else "gentle"
            if edl.color_grade is not None:
                saturation_mean = float(np.clip(0.5 * edl.color_grade.saturation, 0.0, 1.0))
                brightness_mean = float(np.clip(0.5 + 0.5 * edl.color_grade.brightness, 0.0, 1.0))
                contrast_scale = float(edl.color_grade.contrast)
            else:
                saturation_mean = 0.5
                brightness_mean = 0.5
                contrast_scale = color_grade.contrast_scale if color_grade is not None else 1.0
            lab_mean_a = 0.0
            lab_mean_b = 0.0
            eff_color = color_grade
            eff_sub = subtitle_style
            mood = color_grade.mood if color_grade is not None else "neutral"

        features = StyleFeatureVector(
            avg_shot_duration_sec=avg_shot_duration_sec,
            bpm=bpm,
            spectral_centroid_mean=spectral_centroid_mean,
            motion_mean=motion_mean,
            saturation_mean=saturation_mean,
            brightness_mean=brightness_mean,
            lab_mean_a=lab_mean_a,
            lab_mean_b=lab_mean_b,
            contrast_scale=contrast_scale,
            cut_rhythm_class=cut_rhythm_class,
            motion_class=motion_class,
            mood=mood,
        )

        clean_tags = list(dict.fromkeys(t.strip() for t in (tags or []) if t.strip()))
        obs = StyleObservation(
            observation_id=uuid.uuid4().hex[:12],
            idempotency_key=idempotency_key,
            timestamp=datetime.now(timezone.utc),
            source_type="completed_edit",
            task_id=effective_task_id,
            source_label=source_label,
            features=features,
            color_grade=eff_color,
            subtitle_style=eff_sub,
            qc_status=qc_status.value,  # type: ignore[arg-type]
            feedback_score=feedback_score,
            weight=weight,
            tags=clean_tags,
        )
        return self._append_observation(obs)

    # ------------------------------------------------------------------
    # Aggregation & Clustering
    # ------------------------------------------------------------------

    def rebuild_profile(self, ema_alpha: float = 0.25) -> Optional[CreativeTrendProfile]:
        """Recompute style_memory.json from observations.jsonl."""
        all_obs = self._load_observations()
        all_obs.sort(key=lambda o: o.timestamp)
        positive = [o for o in all_obs if o.weight > 0.0]

        if not positive:
            return None

        global_centroid = self._compute_ema_centroid(positive, ema_alpha=ema_alpha)
        rec_color, rec_sub = self._derive_profiles_from_centroid(global_centroid, positive)
        trend_delta = self._compute_trend_delta(positive)
        archetypes = self._discover_archetypes(
            positive, global_centroid, rec_color, rec_sub, ema_alpha
        )

        tag_map: Dict[str, List[StyleObservation]] = {}
        for obs in positive:
            for tag in obs.tags:
                tag_map.setdefault(tag, []).append(obs)
        tag_centroids: Dict[str, StyleFeatureVector] = {
            tag: self._compute_ema_centroid(obs_list, ema_alpha=ema_alpha)
            for tag, obs_list in sorted(tag_map.items())
        }

        profile = CreativeTrendProfile(
            updated_at=datetime.now(timezone.utc),
            total_observations=len(all_obs),
            positive_observations=len(positive),
            ema_alpha=ema_alpha,
            global_centroid=global_centroid,
            recommended_color_grade=rec_color,
            recommended_subtitle_style=rec_sub,
            trend_delta=trend_delta,
            archetypes=archetypes,
            tag_centroids=tag_centroids,
        )
        self._atomic_write_profile(profile)
        return profile

    def load_profile(self) -> Optional[CreativeTrendProfile]:
        """Load cached style_memory.json if present and valid; otherwise return None."""
        if not self.memory_path.exists():
            return None
        try:
            raw = self.memory_path.read_text(encoding="utf-8")
            return CreativeTrendProfile.model_validate_json(raw)
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            warnings.warn(f"Corrupt style_memory.json at {self.memory_path}: {exc}", stacklevel=2)
            return None

    def match_archetype(
        self,
        features: StyleFeatureVector,
        profile: CreativeTrendProfile,
    ) -> Optional[StyleArchetype]:
        """Return the nearest StyleArchetype by normalized Euclidean distance."""
        if not profile.archetypes:
            return None
        target = features.to_normalized_array()
        best_arch = min(
            profile.archetypes,
            key=lambda arch: float(
                np.linalg.norm(target - arch.centroid_features.to_normalized_array())
            ),
        )
        return best_arch

    def reset(self, archive: bool = True) -> None:
        """Archive or delete observations.jsonl and style_memory.json."""
        targets = [self.observations_path, self.memory_path]
        existing = [p for p in targets if p.exists()]
        if not existing:
            return

        if archive:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            archive_dir = self.store_dir / "archive" / stamp
            archive_dir.mkdir(parents=True, exist_ok=True)
            for path in existing:
                shutil.move(str(path), str(archive_dir / path.name))
        else:
            for path in existing:
                path.unlink()

    def export_skill_trends_markdown(
        self,
        skill_dirs: Sequence[Path],
        *,
        min_positive_obs: int = 1,
    ) -> SkillTrendUpdateResult:
        """Render validated CreativeTrendProfile into skill sidecars atomically."""
        profile = self.load_profile()
        if profile is None:
            return SkillTrendUpdateResult(
                updated=False,
                positive_observations=0,
                written_paths=[],
                skipped_reason="No style_memory.json profile available.",
            )

        if profile.positive_observations < min_positive_obs:
            return SkillTrendUpdateResult(
                updated=False,
                positive_observations=profile.positive_observations,
                written_paths=[],
                skipped_reason=(
                    f"positive_observations ({profile.positive_observations}) "
                    f"< min_positive_obs ({min_positive_obs})"
                ),
            )

        markdown = self._render_skill_trends_markdown(profile)
        written_paths: List[Path] = []
        for skill_dir in skill_dirs:
            ref_dir = Path(skill_dir) / "references"
            ref_dir.mkdir(parents=True, exist_ok=True)
            target_path = ref_dir / "learned_trends.md"
            if target_path.exists() and target_path.read_text(encoding="utf-8") == markdown:
                written_paths.append(target_path)
                continue

            tmp_fd, tmp_name = tempfile.mkstemp(
                dir=str(ref_dir), prefix=".learned_trends_", suffix=".tmp"
            )
            try:
                with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                    fh.write(markdown)
                    fh.flush()
                os.replace(tmp_name, target_path)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise
            written_paths.append(target_path)

        return SkillTrendUpdateResult(
            updated=True,
            positive_observations=profile.positive_observations,
            written_paths=written_paths,
        )

    @staticmethod
    def _render_skill_trends_markdown(profile: CreativeTrendProfile) -> str:
        """Render deterministic markdown strictly from validated CreativeTrendProfile fields."""
        c = profile.global_centroid
        cg = profile.recommended_color_grade
        sub = profile.recommended_subtitle_style
        lines = [
            "# Learned Creative Trends",
            "",
            "Auto-generated from validated `CreativeTrendProfile` metrics. Do not edit manually.",
            "",
            "## Summary",
            f"- Positive Observations: {profile.positive_observations}",
            f"- Total Observations: {profile.total_observations}",
            f"- EMA Alpha: {profile.ema_alpha:.2f}",
            f"- Updated At: {profile.updated_at.isoformat()}",
            "",
            "## Global Style Centroid",
            f"- Avg Shot Duration: {c.avg_shot_duration_sec:.2f}s ({c.cut_rhythm_class})",
            f"- Tempo: {c.bpm:.1f} BPM",
            f"- Motion: {c.motion_mean:.2f} ({c.motion_class})",
            f"- Mood: {_sanitize_trend_text(c.mood)}",
            f"- Saturation Mean: {c.saturation_mean:.3f}",
            f"- Brightness Mean: {c.brightness_mean:.3f}",
            f"- Contrast Scale: {c.contrast_scale:.3f}",
            "",
            "## Recommended Grade & Subtitles",
            f"- Color Mood: {_sanitize_trend_text(cg.mood)}",
            f"- LUT Name: {_sanitize_trend_text(cg.lut_name or 'none')}",
            f"- Saturation Scale: {cg.saturation_scale:.3f}",
            f"- Contrast Scale: {cg.contrast_scale:.3f}",
            f"- Subtitle Animation: {sub.animation}",
            f"- Subtitle Font Scale: {sub.font_size_scale:.2f}",
        ]

        if profile.trend_delta is not None:
            td = profile.trend_delta
            lines.extend(
                [
                    "",
                    "## Trend Drift",
                    f"- Window Size: {td.window_size}",
                    f"- Shot Duration Delta: {td.avg_shot_duration_delta_sec:+.2f}s",
                    f"- BPM Delta: {td.bpm_delta:+.1f}",
                    f"- Saturation Delta: {td.saturation_delta:+.3f}",
                    f"- Brightness Delta: {td.brightness_delta:+.3f}",
                    f"- Motion Delta: {td.motion_delta:+.2f}",
                ]
            )

        if profile.archetypes:
            lines.extend(["", "## Style Archetypes"])
            for arch in profile.archetypes:
                lines.append(
                    f"- {_sanitize_trend_text(arch.label)}: "
                    f"samples={arch.sample_count}, "
                    f"bpm={arch.centroid_features.bpm:.1f}, "
                    f"rhythm={arch.centroid_features.cut_rhythm_class}, "
                    f"mood={_sanitize_trend_text(arch.color_grade.mood)}, "
                    f"confidence={arch.confidence:.2f}"
                )

        if profile.tag_centroids:
            lines.extend(["", "## Tag Centroids"])
            for tag, vec in sorted(profile.tag_centroids.items()):
                lines.append(
                    f"- {_sanitize_trend_text(tag)}: "
                    f"bpm={vec.bpm:.1f}, "
                    f"shot={vec.avg_shot_duration_sec:.2f}s, "
                    f"rhythm={vec.cut_rhythm_class}, "
                    f"mood={_sanitize_trend_text(vec.mood)}"
                )

        lines.append("")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    def _load_observations(self) -> List[StyleObservation]:
        if not self.observations_path.exists():
            return []
        observations: List[StyleObservation] = []
        with self.observations_path.open("r", encoding="utf-8") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    observations.append(StyleObservation.model_validate_json(line))
                except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                    warnings.warn(
                        f"Skipping corrupt observation line {line_no} in {self.observations_path}: {exc}",
                        stacklevel=2,
                    )
        return observations

    def _append_observation(self, obs: StyleObservation) -> StyleObservation:
        existing = self._load_observations()
        for prev in existing:
            if prev.idempotency_key == obs.idempotency_key:
                return prev

        self.store_dir.mkdir(parents=True, exist_ok=True)
        with self.observations_path.open("a", encoding="utf-8") as fh:
            fh.write(obs.model_dump_json() + "\n")
            fh.flush()
        return obs

    def _atomic_write_profile(self, profile: CreativeTrendProfile) -> None:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        payload = profile.model_dump_json(indent=2)
        tmp_fd, tmp_name = tempfile.mkstemp(
            dir=str(self.store_dir), prefix=".style_memory_", suffix=".tmp"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
            os.replace(tmp_name, self.memory_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    @staticmethod
    def _feature_to_raw_array(f: StyleFeatureVector) -> np.ndarray:
        return np.array(
            [
                f.avg_shot_duration_sec,
                f.bpm,
                f.spectral_centroid_mean,
                f.motion_mean,
                f.saturation_mean,
                f.brightness_mean,
                f.lab_mean_a,
                f.lab_mean_b,
                f.contrast_scale,
            ],
            dtype=np.float64,
        )

    def _compute_ema_centroid(
        self, observations: Sequence[StyleObservation], ema_alpha: float
    ) -> StyleFeatureVector:
        ema = self._feature_to_raw_array(observations[0].features)
        mood_scores: Dict[str, float] = {observations[0].features.mood: observations[0].weight}

        for obs in observations[1:]:
            alpha = float(np.clip(ema_alpha * obs.weight, 0.0, 1.0))
            vec = self._feature_to_raw_array(obs.features)
            ema = (1.0 - alpha) * ema + alpha * vec
            for m in list(mood_scores.keys()):
                mood_scores[m] *= 1.0 - alpha
            mood_scores[obs.features.mood] = mood_scores.get(obs.features.mood, 0.0) + alpha

        avg_shot = max(0.05, float(ema[0]))
        bpm = float(np.clip(ema[1], 1.0, 400.0))
        spectral = max(0.0, float(ema[2]))
        motion_mean = max(0.0, float(ema[3]))
        sat = float(np.clip(ema[4], 0.0, 1.0))
        bright = float(np.clip(ema[5], 0.0, 1.0))
        lab_a = float(ema[6])
        lab_b = float(ema[7])
        contrast = max(0.0, float(ema[8]))
        dominant_mood = max(mood_scores.items(), key=lambda kv: kv[1])[0]

        return StyleFeatureVector(
            avg_shot_duration_sec=avg_shot,
            bpm=bpm,
            spectral_centroid_mean=spectral,
            motion_mean=motion_mean,
            saturation_mean=sat,
            brightness_mean=bright,
            lab_mean_a=lab_a,
            lab_mean_b=lab_b,
            contrast_scale=contrast,
            cut_rhythm_class=_classify_rhythm(avg_shot),
            motion_class=_classify_motion(motion_mean),
            mood=dominant_mood,
        )

    @staticmethod
    def _derive_profiles_from_centroid(
        centroid: StyleFeatureVector,
        observations: Sequence[StyleObservation],
    ) -> Tuple[ColorGradeProfile, SubtitleStyleProfile]:
        transfer = StyleTransfer()
        mood_key = centroid.mood if centroid.mood in transfer.MOOD_PROFILES else "neutral"
        base_color = transfer.MOOD_PROFILES[mood_key]
        color_grade = ColorGradeProfile(
            mood=base_color.mood,
            shadows_rgb=base_color.shadows_rgb,
            midtones_rgb=base_color.midtones_rgb,
            highlights_rgb=base_color.highlights_rgb,
            saturation_scale=base_color.saturation_scale,
            contrast_scale=centroid.contrast_scale,
            lut_name=base_color.lut_name,
        )
        motion = MotionProfile(
            mean_magnitude=centroid.motion_mean,
            peak_magnitude=centroid.motion_mean,
            motion_class=centroid.motion_class,
        )
        audio = AudioProfile(
            bpm=centroid.bpm,
            beat_times=[],
            spectral_centroid_mean=centroid.spectral_centroid_mean,
            zcr_mean=0.0,
            energy_envelope=[],
            tempo_stability=0.0,
        )
        subtitle_style = transfer.select_subtitle_style(motion, audio)

        # If observations carry explicit color_grade profiles, average their continuous RGB/scale fields
        graded = [o for o in observations if o.color_grade is not None]
        if graded:
            weights = np.array([o.weight for o in graded], dtype=np.float64)
            w_sum = float(np.sum(weights))
            if w_sum > 0.0:
                norm_w = weights / w_sum
                shadows = tuple(
                    float(
                        np.clip(
                            np.sum(
                                [w * o.color_grade.shadows_rgb[i] for w, o in zip(norm_w, graded)]
                            ),
                            0.0,
                            2.0,
                        )
                    )
                    for i in range(3)
                )
                midtones = tuple(
                    float(
                        np.clip(
                            np.sum(
                                [w * o.color_grade.midtones_rgb[i] for w, o in zip(norm_w, graded)]
                            ),
                            0.0,
                            2.0,
                        )
                    )
                    for i in range(3)
                )
                highlights = tuple(
                    float(
                        np.clip(
                            np.sum(
                                [
                                    w * o.color_grade.highlights_rgb[i]
                                    for w, o in zip(norm_w, graded)
                                ]
                            ),
                            0.0,
                            2.0,
                        )
                    )
                    for i in range(3)
                )
                sat_scale = float(
                    np.clip(
                        np.sum(
                            [w * o.color_grade.saturation_scale for w, o in zip(norm_w, graded)]
                        ),
                        0.0,
                        3.0,
                    )
                )
                color_grade = ColorGradeProfile(
                    mood=base_color.mood,
                    shadows_rgb=shadows,  # type: ignore[arg-type]
                    midtones_rgb=midtones,  # type: ignore[arg-type]
                    highlights_rgb=highlights,  # type: ignore[arg-type]
                    saturation_scale=sat_scale,
                    contrast_scale=centroid.contrast_scale,
                    lut_name=base_color.lut_name,
                )
        return color_grade, subtitle_style

    @staticmethod
    def _compute_trend_delta(observations: Sequence[StyleObservation]) -> TrendDelta:
        window_size = min(5, len(observations))
        recent = observations[-window_size:]

        base_shot = float(np.mean([o.features.avg_shot_duration_sec for o in observations]))
        base_bpm = float(np.mean([o.features.bpm for o in observations]))
        base_sat = float(np.mean([o.features.saturation_mean for o in observations]))
        base_bright = float(np.mean([o.features.brightness_mean for o in observations]))
        base_motion = float(np.mean([o.features.motion_mean for o in observations]))

        rec_shot = float(np.mean([o.features.avg_shot_duration_sec for o in recent]))
        rec_bpm = float(np.mean([o.features.bpm for o in recent]))
        rec_sat = float(np.mean([o.features.saturation_mean for o in recent]))
        rec_bright = float(np.mean([o.features.brightness_mean for o in recent]))
        rec_motion = float(np.mean([o.features.motion_mean for o in recent]))

        d_shot = rec_shot - base_shot
        d_bpm = rec_bpm - base_bpm
        d_sat = rec_sat - base_sat
        d_bright = rec_bright - base_bright
        d_motion = rec_motion - base_motion

        summary = (
            f"W={window_size}: shot {d_shot:+.2f}s, "
            f"bpm {d_bpm:+.1f}, sat {d_sat:+.2f}, motion {d_motion:+.2f}"
        )
        return TrendDelta(
            window_size=window_size,
            avg_shot_duration_delta_sec=d_shot,
            bpm_delta=d_bpm,
            saturation_delta=d_sat,
            brightness_delta=d_bright,
            motion_delta=d_motion,
            summary=summary,
        )

    def _discover_archetypes(
        self,
        positive: Sequence[StyleObservation],
        global_centroid: StyleFeatureVector,
        rec_color: ColorGradeProfile,
        rec_sub: SubtitleStyleProfile,
        ema_alpha: float,
    ) -> List[StyleArchetype]:
        n = len(positive)
        if n < 6:
            return [
                StyleArchetype(
                    archetype_id="default",
                    label=f"Default ({global_centroid.mood})",
                    sample_count=n,
                    centroid_features=global_centroid,
                    color_grade=rec_color,
                    subtitle_style=rec_sub,
                    confidence=min(1.0, n / 6.0),
                )
            ]

        x = np.vstack([o.features.to_normalized_array() for o in positive])
        k = min(4, max(2, n // 4))

        try:
            from sklearn.mixture import GaussianMixture

            gmm = GaussianMixture(n_components=k, random_state=42, reg_covar=1e-4)
            labels = gmm.fit_predict(x)
        except ImportError:
            labels = _numpy_kmeans(x, k=k, seed=42)

        archetypes: List[StyleArchetype] = []
        for cluster_id in sorted(set(int(lbl) for lbl in labels)):
            cluster_obs = [positive[i] for i in range(n) if int(labels[i]) == cluster_id]
            if not cluster_obs:
                continue
            c_centroid = self._compute_ema_centroid(cluster_obs, ema_alpha=ema_alpha)
            c_color, c_sub = self._derive_profiles_from_centroid(c_centroid, cluster_obs)
            archetypes.append(
                StyleArchetype(
                    archetype_id=f"archetype_{cluster_id}",
                    label=f"{c_centroid.mood} ({c_centroid.cut_rhythm_class})",
                    sample_count=len(cluster_obs),
                    centroid_features=c_centroid,
                    color_grade=c_color,
                    subtitle_style=c_sub,
                    confidence=float(np.clip(len(cluster_obs) / float(n), 0.0, 1.0)),
                )
            )
        return archetypes
