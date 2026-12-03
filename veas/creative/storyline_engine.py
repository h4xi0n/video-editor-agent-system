"""Multi-act narrative storyline synthesis aligned to music structure and clip profiles."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple

import numpy as np
from scipy import signal as scipy_signal

from veas.creative.reference_analyzer import ReferenceAnalyzer
from veas.creative.slowmo_master import SlowMoMaster, collect_video_paths
from veas.models.creative import (
    ClipProfile,
    DominantPalette,
    MusicStructure,
    MusicZone,
    StoryBeat,
    StorylinePlan,
)
from veas.models.edl import AudioBed, ExecutionMode, TimelineEDL, VideoSegment

try:
    import librosa
except ImportError:
    librosa = None  # type: ignore[assignment]


def _delta_e(p1: DominantPalette, p2: DominantPalette) -> float:
    """Compute approximate perceptual CIELAB distance between two palettes' primary centroids."""
    if not p1.lab_centroids or not p2.lab_centroids:
        return 50.0
    c1 = np.asarray(p1.lab_centroids[0], dtype=float)
    c2 = np.asarray(p2.lab_centroids[0], dtype=float)
    return float(np.linalg.norm(c1 - c2))


def _snap_to_beat(timestamp: float, beat_times: List[float], tolerance: float = 0.5) -> tuple[float, bool]:
    """Snap a timestamp to the nearest beat within tolerance."""
    if not beat_times:
        return round(timestamp, 3), False
    nearest = min(beat_times, key=lambda b: abs(b - timestamp))
    if abs(nearest - timestamp) <= tolerance:
        return round(nearest, 3), True
    return round(timestamp, 3), False


class StorylineEngine:
    """Profiles raw clips, analyzes music energy/drops, and builds a 5-act narrative storyline."""

    def __init__(
        self,
        slowmo_master: Optional[SlowMoMaster] = None,
        reference_analyzer: Optional[ReferenceAnalyzer] = None,
    ) -> None:
        self.slowmo_master = slowmo_master or SlowMoMaster()
        self.reference_analyzer = reference_analyzer or ReferenceAnalyzer()

    def profile_clips(self, video_paths: List[Path]) -> List[ClipProfile]:
        """Profile a collection of raw video clips for narrative role assignment."""
        expanded = collect_video_paths(video_paths)
        if not expanded:
            raise ValueError("No video files found in the provided video_paths")

        profiles: List[ClipProfile] = []
        for path in expanded:
            fps, dur, width, height = self.slowmo_master._probe_video_metadata(path)
            motion = self.reference_analyzer._extract_motion_profile(path)
            palette = self.reference_analyzer._extract_dominant_palette(path, dur)
            slowmo_cands = self.slowmo_master.analyze_clip(path, min_confidence=0.45)

            stability = (
                slowmo_cands[0].stability_score
                if slowmo_cands
                else float(np.clip(1.0 - motion.mean_magnitude / 25.0, 0.2, 0.98))
            )

            shot_role: Literal["establishing", "action", "detail", "atmospheric"]
            if motion.motion_class in ("dynamic", "frantic") or len(slowmo_cands) > 0:
                shot_role = "action"
            elif motion.motion_class in ("static", "gentle") and dur >= 4.0:
                shot_role = "establishing"
            elif dur < 4.0 and palette.saturation_mean >= 0.45:
                shot_role = "detail"
            else:
                shot_role = "atmospheric"

            profiles.append(
                ClipProfile(
                    source_path=str(path),
                    duration_sec=dur,
                    fps=fps,
                    width=width,
                    height=height,
                    motion=motion,
                    palette=palette,
                    stability_score=round(stability, 4),
                    has_speech=False,
                    shot_role=shot_role,
                    slowmo_candidates=slowmo_cands,
                )
            )
        return profiles

    @staticmethod
    def analyze_kick_band(
        y: np.ndarray,
        sr: int,
    ) -> Tuple[List[float], List[float], float, Optional[float], float]:
        """Refine beat onsets, intro-skip, dip, and drop timestamps using a 20-150 Hz kick bandpass.

        Works with pure SciPy/NumPy so both [creative] and core-only installs get kick-band
        beat/drop detection.
        """
        duration_sec = max(1.0, len(y) / max(sr, 1))
        if len(y) < 32 or sr <= 350:
            n_pts = max(10, int(duration_sec * 10))
            return [0.5] * n_pts, [], 0.0, None, duration_sec * 0.65

        nyq = 0.5 * sr
        low = max(20.0 / nyq, 1e-4)
        high = min(150.0 / nyq, 0.99)
        if high <= low:
            low, high = 0.01, 0.45
        sos = scipy_signal.butter(4, [low, high], btype="bandpass", output="sos")
        kick_y = scipy_signal.sosfiltfilt(sos, y.astype(np.float64))

        step = max(1, int(sr / 10))
        chunks = [
            float(np.sqrt(np.mean(kick_y[i : i + step] ** 2)))
            for i in range(0, len(kick_y), step)
        ]
        env = np.asarray(chunks, dtype=np.float64)
        mx = float(np.max(env)) if len(env) > 0 else 1.0
        norm_env = np.clip(env / max(mx, 1e-6), 0.0, 1.0)

        # Peak-pick kick onsets (minimum ~0.25s between kicks -> distance=2 at 10 Hz)
        peaks, _ = scipy_signal.find_peaks(norm_env, height=0.25, distance=2)
        kick_beats = [round(float(p) / 10.0, 3) for p in peaks]

        # Skip slow intro: first frame where kick energy reaches >= 35% of peak
        intro_candidates = np.where(norm_env >= 0.35)[0]
        intro_skip_sec = round(float(intro_candidates[0]) / 10.0, 3) if len(intro_candidates) > 0 else 0.0

        # Drop detection: largest positive 1-second energy jump after intro
        drop_idx = int(np.argmax(norm_env))
        if len(norm_env) > 12:
            diffs = norm_env[5:] - norm_env[:-5]
            start_search = min(len(diffs) - 1, max(0, int(intro_skip_sec * 10)))
            if start_search < len(diffs):
                best_jump = int(np.argmax(diffs[start_search:])) + start_search
                drop_idx = min(len(norm_env) - 1, best_jump + 5)
        drop_ts = round(float(drop_idx) / 10.0, 3)

        # Dip detection: local minimum in the 3s window before the drop
        dip_ts: Optional[float] = None
        w_start = max(0, drop_idx - 30)
        if drop_idx > w_start + 2:
            dip_local = w_start + int(np.argmin(norm_env[w_start:drop_idx]))
            dip_ts = round(float(dip_local) / 10.0, 3)

        return (
            [round(float(v), 4) for v in norm_env],
            kick_beats,
            intro_skip_sec,
            dip_ts,
            drop_ts,
        )

    def analyze_music_array(
        self,
        y: np.ndarray,
        sr: int,
        source_path: str = "memory.wav",
    ) -> MusicStructure:
        """Analyze an in-memory mono waveform using kick-band onset refinement (SciPy)."""
        duration_sec = max(1.0, len(y) / max(sr, 1))
        energy_envelope, kick_beats, intro_skip_sec, dip_ts, kick_drop_ts = self.analyze_kick_band(
            y, sr
        )
        bpm = 120.0
        if len(kick_beats) >= 2:
            ibis = np.diff(kick_beats)
            med_ibi = float(np.median(ibis))
            if med_ibi > 0.15:
                bpm = float(np.clip(60.0 / med_ibi, 40.0, 300.0))
        beat_times = kick_beats or [
            round(t, 3) for t in np.arange(0.0, duration_sec, 60.0 / bpm)
        ]
        zones, seg_drop_ts = self._segment_music_zones(energy_envelope, duration_sec)
        drop_ts = kick_drop_ts if kick_drop_ts > 0.0 else seg_drop_ts
        return MusicStructure(
            source_path=source_path,
            duration_sec=round(duration_sec, 3),
            bpm=round(bpm, 2),
            beat_times=sorted(beat_times),
            energy_envelope=energy_envelope,
            zones=zones,
            drop_timestamp_sec=round(drop_ts, 3),
            intro_skip_sec=intro_skip_sec,
            dip_timestamp_sec=dip_ts,
        )

    def analyze_music(self, music_path: Path) -> MusicStructure:
        """Analyze a music track's BPM, beat grid, kick-band drops, and structural zones."""
        bpm = 120.0
        duration_sec = 30.0
        beat_times: List[float] = []
        energy_envelope: List[float] = []
        intro_skip_sec = 0.0
        dip_ts: Optional[float] = None
        kick_drop_ts: Optional[float] = None

        if librosa is not None:
            try:
                y, sr = librosa.load(str(music_path), sr=22050, mono=True)
                if len(y) > 0:
                    duration_sec = float(len(y) / sr)
                    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
                    bpm = float(np.atleast_1d(tempo)[0]) or 120.0
                    bpm = float(np.clip(bpm, 40.0, 300.0))
                    beat_times = [
                        round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)
                    ]
                    hop = max(1, int(sr / 10))
                    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
                    peak = float(np.max(rms)) if len(rms) > 0 else 1.0
                    norm = rms / max(peak, 1e-6)
                    energy_envelope = [round(float(v), 4) for v in np.clip(norm, 0.0, 1.0)]
                    _, kick_beats, intro_skip_sec, dip_ts, kick_drop_ts = self.analyze_kick_band(
                        y, int(sr)
                    )
                    if kick_beats and beat_times:
                        beat_times = [
                            min(kick_beats, key=lambda kb: abs(kb - bt))
                            if abs(min(kick_beats, key=lambda kb: abs(kb - bt)) - bt) <= 0.12
                            else bt
                            for bt in beat_times
                        ]
            except Exception:
                energy_envelope = []

        if not energy_envelope:
            # Deterministic scipy / wave fallback when librosa is unavailable or file is synthetic
            if music_path.exists() and music_path.suffix.lower() == ".wav":
                try:
                    with wave.open(str(music_path), "rb") as wf:
                        n_frames = wf.getnframes()
                        sr = wf.getframerate() or 44100
                        duration_sec = max(1.0, n_frames / sr)
                        raw = np.frombuffer(wf.readframes(n_frames), dtype=np.int16).astype(float)
                        if len(raw) > 0:
                            (
                                energy_envelope,
                                kick_beats,
                                intro_skip_sec,
                                dip_ts,
                                kick_drop_ts,
                            ) = self.analyze_kick_band(raw, int(sr))
                            if kick_beats:
                                beat_times = kick_beats
                except Exception:
                    energy_envelope = []

        if not energy_envelope:
            # Synthetic 30s 10Hz curve: intro -> buildup -> drop -> breakdown -> outro
            n_pts = int(duration_sec * 10)
            t = np.linspace(0.0, 1.0, n_pts)
            curve = (
                0.25
                + 0.45 * np.exp(-((t - 0.65) ** 2) / 0.025)
                + 0.25 * np.clip((t - 0.15) / 0.45, 0.0, 1.0) * (1.0 - np.clip((t - 0.8) / 0.2, 0.0, 1.0))
            )
            curve = np.clip(curve / max(float(np.max(curve)), 1e-6), 0.0, 1.0)
            energy_envelope = [round(float(v), 4) for v in curve]

        if not beat_times:
            beat_interval = 60.0 / bpm
            beat_times = [round(t, 3) for t in np.arange(0.0, duration_sec, beat_interval)]

        zones, seg_drop_ts = self._segment_music_zones(energy_envelope, duration_sec)
        drop_ts = kick_drop_ts if (kick_drop_ts is not None and kick_drop_ts > 0.0) else seg_drop_ts
        return MusicStructure(
            source_path=str(music_path),
            duration_sec=round(duration_sec, 3),
            bpm=round(bpm, 2),
            beat_times=sorted(beat_times),
            energy_envelope=energy_envelope,
            zones=zones,
            drop_timestamp_sec=round(drop_ts, 3),
            intro_skip_sec=intro_skip_sec,
            dip_timestamp_sec=dip_ts,
        )

    @staticmethod
    def _segment_music_zones(
        energy_envelope: List[float], duration_sec: float
    ) -> tuple[List[MusicZone], float]:
        """Partition normalized 10 Hz energy envelope into structural MusicZones."""
        arr = np.asarray(energy_envelope, dtype=float)
        n = len(arr)
        peak_idx = int(np.argmax(arr))
        drop_ts = (peak_idx / max(n, 1)) * duration_sec

        b1 = round(duration_sec * 0.15, 3)
        b2 = round(max(b1 + 0.5, min(duration_sec * 0.55, drop_ts - 0.5)), 3)
        b3 = round(min(duration_sec * 0.82, max(b2 + 1.0, drop_ts + duration_sec * 0.18)), 3)
        b4 = round(duration_sec, 3)

        def _stats(t0: float, t1: float) -> tuple[float, float]:
            i0 = max(0, min(n - 1, int((t0 / max(duration_sec, 1e-6)) * n)))
            i1 = max(i0 + 1, min(n, int((t1 / max(duration_sec, 1e-6)) * n)))
            sl = arr[i0:i1]
            return round(float(np.mean(sl)), 4), round(float(np.max(sl)), 4)

        zones: List[MusicZone] = []
        specs = [
            ("intro", 0.0, b1),
            ("buildup", b1, b2),
            ("drop", b2, b3),
        ]
        if duration_sec >= 25.0 and b3 < b4 - 3.0:
            mid_out = round(b3 + (b4 - b3) * 0.4, 3)
            specs.append(("breakdown", b3, mid_out))
            specs.append(("outro", mid_out, b4))
        else:
            specs.append(("outro", b3, b4))

        for z_type, s, e in specs:
            if e > s:
                mean_e, peak_e = _stats(s, e)
                zones.append(
                    MusicZone(
                        zone_type=z_type,  # type: ignore[arg-type]
                        start_sec=s,
                        end_sec=e,
                        mean_energy=mean_e,
                        peak_energy=peak_e,
                    )
                )
        return zones, drop_ts

    def build_storyline(
        self,
        video_paths: List[Path],
        music_path: Path,
        theme: str = "cinematic",
        task_id: str = "VEAS-02",
        target_duration_sec: Optional[float] = None,
    ) -> StorylinePlan:
        """Synthesize a 5-act StorylinePlan synchronized to music drops and clip roles."""
        profiles = self.profile_clips(video_paths)
        music = self.analyze_music(music_path)
        total_dur = target_duration_sec if target_duration_sec and target_duration_sec > 0 else music.duration_sec

        # Partition timeline into 5 acts aligned to music structure
        drop_ts = min(max(music.drop_timestamp_sec, total_dur * 0.50), total_dur * 0.78)
        act_windows: List[tuple[Literal["hook", "setup", "rising_action", "climax", "resolution"], float, float]] = [
            ("hook", 0.0, round(total_dur * 0.10, 3)),
            ("setup", round(total_dur * 0.10, 3), round(total_dur * 0.30, 3)),
            ("rising_action", round(total_dur * 0.30, 3), round(drop_ts, 3)),
            ("climax", round(drop_ts, 3), round(total_dur * 0.85, 3)),
            ("resolution", round(total_dur * 0.85, 3), round(total_dur, 3)),
        ]

        beats: List[StoryBeat] = []
        last_source: Optional[str] = None
        last_palette: Optional[DominantPalette] = None

        # Identify hero slow-mo clip (highest slowmo_score or highest peak_magnitude)
        hero_clip = max(
            profiles,
            key=lambda p: (
                p.slowmo_candidates[0].slowmo_score if p.slowmo_candidates else 0.0,
                p.motion.peak_magnitude,
            ),
        )

        def _pick_clip(
            preferred_roles: tuple[str, ...],
            prefer_high_motion: bool = False,
            avoid_source: Optional[str] = None,
            check_palette: bool = False,
        ) -> ClipProfile:
            candidates = [p for p in profiles if len(profiles) == 1 or p.source_path != avoid_source]
            if not candidates:
                candidates = list(profiles)

            def _rank(p: ClipProfile) -> tuple[int, float, float]:
                role_match = 1 if p.shot_role in preferred_roles else 0
                palette_bonus = 0.0
                if check_palette and last_palette is not None and len(candidates) > 1:
                    de = _delta_e(p.palette, last_palette)
                    palette_bonus = -10.0 if de < 8.0 else min(de, 30.0) / 30.0
                motion_val = p.motion.mean_magnitude if prefer_high_motion else -p.motion.mean_magnitude
                return (role_match, palette_bonus, motion_val)

            return max(candidates, key=_rank)

        for act_name, t_start, t_end in act_windows:
            if t_end <= t_start:
                continue
            if act_name == "hook":
                clip = _pick_clip(("detail", "action"), prefer_high_motion=True, avoid_source=last_source)
                dur = min(t_end - t_start, clip.duration_sec, 3.0)
                end_snapped, aligned = _snap_to_beat(t_start + dur, music.beat_times)
                end_snapped = max(t_start + 0.5, min(t_end, end_snapped))
                in_pt = 0.0
                out_pt = min(clip.duration_sec, max(0.5, end_snapped - t_start))
                beats.append(
                    StoryBeat(
                        act="hook",
                        source_path=clip.source_path,
                        in_sec=in_pt,
                        out_sec=round(out_pt, 3),
                        timeline_start_sec=t_start,
                        timeline_end_sec=round(t_start + out_pt, 3),
                        speed_factor=1.0,
                        use_minterpolate=False,
                        beat_aligned=aligned,
                        narrative_role="visual_hook",
                    )
                )
                last_source = clip.source_path
                last_palette = clip.palette

            elif act_name == "setup":
                clip = _pick_clip(("establishing", "atmospheric"), prefer_high_motion=False, avoid_source=last_source)
                seg_dur = min(t_end - t_start, clip.duration_sec)
                beats.append(
                    StoryBeat(
                        act="setup",
                        source_path=clip.source_path,
                        in_sec=0.0,
                        out_sec=round(max(0.5, seg_dur), 3),
                        timeline_start_sec=t_start,
                        timeline_end_sec=round(t_start + max(0.5, seg_dur), 3),
                        speed_factor=1.0,
                        use_minterpolate=False,
                        beat_aligned=True,
                        narrative_role="establishing_wide",
                    )
                )
                last_source = clip.source_path
                last_palette = clip.palette

            elif act_name == "rising_action":
                cursor = t_start
                step_dur = 2.5
                idx = 0
                while cursor < t_end - 0.4:
                    target_cut = min(t_end, cursor + max(1.0, step_dur - idx * 0.4))
                    snapped, aligned = _snap_to_beat(target_cut, music.beat_times)
                    snapped = max(cursor + 0.5, min(t_end, snapped))
                    is_final_before_climax = snapped >= t_end - 0.4
                    avoid_set = {last_source} if last_source else set()
                    if is_final_before_climax and len(profiles) > 2:
                        avoid_set.add(hero_clip.source_path)

                    pool = [p for p in profiles if p.source_path not in avoid_set]
                    if not pool:
                        pool = [p for p in profiles if p.source_path != last_source] or list(profiles)
                    clip = max(
                        pool,
                        key=lambda p: (
                            1 if p.shot_role in ("action", "detail") else 0,
                            (
                                -10.0
                                if last_palette is not None
                                and len(pool) > 1
                                and _delta_e(p.palette, last_palette) < 8.0
                                else (
                                    min(_delta_e(p.palette, last_palette), 30.0) / 30.0
                                    if last_palette is not None
                                    else 0.0
                                )
                            ),
                            p.motion.mean_magnitude,
                        ),
                    )
                    src_dur = min(clip.duration_sec, snapped - cursor)
                    beats.append(
                        StoryBeat(
                            act="rising_action",
                            source_path=clip.source_path,
                            in_sec=0.0,
                            out_sec=round(max(0.5, src_dur), 3),
                            timeline_start_sec=round(cursor, 3),
                            timeline_end_sec=round(cursor + max(0.5, src_dur), 3),
                            speed_factor=1.0,
                            use_minterpolate=False,
                            beat_aligned=aligned,
                            narrative_role=f"escalation_cut_{idx + 1}",
                        )
                    )
                    cursor = round(cursor + max(0.5, src_dur), 3)
                    last_source = clip.source_path
                    last_palette = clip.palette
                    idx += 1

            elif act_name == "climax":
                hero_cand = hero_clip.slowmo_candidates[0] if hero_clip.slowmo_candidates else None
                speed = hero_cand.recommended_speed if hero_cand else 0.5
                use_minterp = hero_cand.use_minterpolate if hero_cand else (hero_clip.fps < 48.0)
                in_sec = hero_cand.start_sec if hero_cand else 0.0
                raw_out = hero_cand.end_sec if hero_cand else min(hero_clip.duration_sec, 3.0)
                tl_dur = min(t_end - t_start, (raw_out - in_sec) / speed)
                out_sec = min(hero_clip.duration_sec, in_sec + max(0.5, tl_dur * speed))

                beats.append(
                    StoryBeat(
                        act="climax",
                        source_path=hero_clip.source_path,
                        in_sec=round(in_sec, 3),
                        out_sec=round(out_sec, 3),
                        timeline_start_sec=t_start,
                        timeline_end_sec=round(t_start + max(0.5, (out_sec - in_sec) / speed), 3),
                        speed_factor=speed,
                        use_minterpolate=use_minterp,
                        beat_aligned=True,
                        narrative_role="hero_slowmo",
                    )
                )
                last_source = hero_clip.source_path
                last_palette = hero_clip.palette

            elif act_name == "resolution":
                clip = _pick_clip(("atmospheric", "establishing"), prefer_high_motion=False, avoid_source=last_source)
                seg_dur = min(t_end - t_start, clip.duration_sec)
                beats.append(
                    StoryBeat(
                        act="resolution",
                        source_path=clip.source_path,
                        in_sec=0.0,
                        out_sec=round(max(0.5, seg_dur), 3),
                        timeline_start_sec=t_start,
                        timeline_end_sec=round(t_start + max(0.5, seg_dur), 3),
                        speed_factor=1.0,
                        use_minterpolate=False,
                        beat_aligned=True,
                        narrative_role="closing_cooldown",
                    )
                )
                last_source = clip.source_path
                last_palette = clip.palette

        act_summary: Dict[str, int] = {}
        for b in beats:
            act_summary[b.act] = act_summary.get(b.act, 0) + 1

        final_dur = max(b.timeline_end_sec for b in beats)
        return StorylinePlan(
            task_id=task_id,
            theme=theme,
            music=music,
            beats=beats,
            total_duration_sec=round(final_dur, 3),
            act_summary=act_summary,
        )

    def to_edl(self, plan: StorylinePlan, task_id: Optional[str] = None) -> TimelineEDL:
        """Compile a StorylinePlan into a frame-accurate TimelineEDL with music AudioBed."""
        segments = [
            VideoSegment(
                segment_id=f"{beat.act}_{idx:02d}",
                source_path=Path(beat.source_path),
                in_point_sec=beat.in_sec,
                out_point_sec=beat.out_sec,
                speed_factor=beat.speed_factor,
                execution_mode=ExecutionMode.FRAME_ACCURATE,
                slowmo_interpolation="minterpolate" if beat.use_minterpolate else "none",
                audio_mode="mute" if beat.speed_factor < 1.0 else "keep",
            )
            for idx, beat in enumerate(plan.beats)
        ]
        return TimelineEDL(
            task_id=task_id or plan.task_id,
            segments=segments,
            audio_bed=AudioBed(
                source_path=Path(plan.music.source_path),
                base_volume_db=-12.0,
                ducking_enabled=True,
            ),
        )
