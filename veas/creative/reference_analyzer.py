"""Reference video analysis: shot boundary detection, palette extraction, audio and motion profiling."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple, Union

import numpy as np

from veas.models.creative import (
    AudioProfile,
    DominantPalette,
    MotionProfile,
    ReferenceAnalysis,
    ShotBoundary,
    TextStyleProfile,
)

# Optional heavy dependencies — kept at module level for clean mocking and graceful fallback
try:
    import scenedetect
    from scenedetect import ContentDetector
except ImportError:
    scenedetect = None  # type: ignore[assignment]
    ContentDetector = None  # type: ignore[assignment,misc]

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]

try:
    import librosa
except ImportError:
    librosa = None  # type: ignore[assignment]

try:
    from sklearn.cluster import KMeans
except ImportError:
    KMeans = None  # type: ignore[assignment,misc]

try:
    from skimage.color import lab2rgb, rgb2lab
except ImportError:
    lab2rgb = None  # type: ignore[assignment]
    rgb2lab = None  # type: ignore[assignment]

try:
    from PIL import Image as PILImage  # type: ignore[import-not-found]
except ImportError:
    PILImage = None  # type: ignore[assignment]

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})


def _relative_luminance(rgb: np.ndarray) -> float:
    """Compute WCAG relative luminance for an [0-255] RGB triple."""
    c = np.clip(rgb[:3] / 255.0, 0.0, 1.0)
    lin = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def _contrast_ratio(rgb_a: np.ndarray, rgb_b: np.ndarray) -> float:
    """Compute WCAG contrast ratio (>= 1.0) between two [0-255] RGB colors."""
    la = _relative_luminance(rgb_a)
    lb = _relative_luminance(rgb_b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


_FLOAT_RE = re.compile(r"[-+]?\d*\.\d+|\d+")


def _rgb_to_hex(rgb: np.ndarray) -> str:
    """Convert an RGB [0-255] 3-element array to #RRGGBB."""
    r, g, b = (int(np.clip(round(c), 0, 255)) for c in rgb[:3])
    return f"#{r:02X}{g:02X}{b:02X}"


def _rgb_to_lab_approx(rgb_norm: np.ndarray) -> np.ndarray:
    """Pure-NumPy approximate sRGB [0,1] -> CIELAB conversion when skimage is unavailable."""
    if rgb2lab is not None:
        return rgb2lab(rgb_norm.reshape(1, -1, 3)).reshape(-1, 3)

    # Linearize sRGB
    lin = np.where(rgb_norm <= 0.04045, rgb_norm / 12.92, ((rgb_norm + 0.055) / 1.055) ** 2.4)
    # sRGB to XYZ (D65)
    m = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    )
    xyz = lin @ m.T
    # Normalize by D65 white point
    xyz_ref = np.array([0.95047, 1.00000, 1.08883])
    xyz_n = xyz / xyz_ref
    eps = 0.008856
    kappa = 903.3
    f = np.where(xyz_n > eps, np.cbrt(xyz_n), (kappa * xyz_n + 16.0) / 116.0)
    L = 116.0 * f[:, 1] - 16.0
    a = 500.0 * (f[:, 0] - f[:, 1])
    b = 200.0 * (f[:, 1] - f[:, 2])
    return np.stack([L, a, b], axis=1)


def _compute_hsv_means(rgb_norm: np.ndarray) -> tuple[float, float]:
    """Compute mean HSV saturation and value (brightness) from [0,1] RGB pixels."""
    cmax = np.max(rgb_norm, axis=1)
    cmin = np.min(rgb_norm, axis=1)
    delta = cmax - cmin
    sat = np.where(cmax > 1e-6, delta / np.where(cmax > 1e-6, cmax, 1.0), 0.0)
    return float(np.clip(np.mean(sat), 0.0, 1.0)), float(np.clip(np.mean(cmax), 0.0, 1.0))


class ReferenceAnalyzer:
    """Extracts a complete creative fingerprint from a reference video clip."""

    DEFAULT_FRAME_SAMPLE_RATE: int = 1
    PALETTE_K: int = 5

    def __init__(
        self,
        threshold: float = 27.0,
        min_scene_len: int = 15,
        frame_sample_rate: int = 1,
        palette_k: int = 5,
    ) -> None:
        self.threshold = threshold
        self.min_scene_len = min_scene_len
        self.frame_sample_rate = frame_sample_rate
        self.palette_k = palette_k

    @staticmethod
    def _default_palette() -> DominantPalette:
        return DominantPalette(
            hex_colors=["#808080"],
            lab_centroids=[[53.59, 0.0, 0.0]],
            saturation_mean=0.0,
            brightness_mean=0.5,
        )

    def analyze(self, video_path: Path | str) -> ReferenceAnalysis:
        """Run the full analysis pipeline and return a validated ReferenceAnalysis."""
        path = Path(video_path)
        if not path.exists():
            raise FileNotFoundError(f"Reference video not found: {path}")

        palette = self._extract_palette(path, k=self.palette_k)
        audio = self._analyze_audio(path)
        motion = self._estimate_motion(path)
        shot_boundaries = self._detect_shot_boundaries(path)

        duration_sec = sum(sb.duration_sec for sb in shot_boundaries) if shot_boundaries else 60.0
        if duration_sec <= 0.0:
            duration_sec = 60.0
        avg_shot_duration_sec = (
            duration_sec / len(shot_boundaries) if shot_boundaries else duration_sec
        )
        cut_rhythm_class = self._classify_cut_rhythm(avg_shot_duration_sec)

        return ReferenceAnalysis(
            source_path=str(path.resolve()),
            duration_sec=duration_sec,
            shot_boundaries=shot_boundaries,
            audio=audio,
            motion=motion,
            palette=palette,
            avg_shot_duration_sec=avg_shot_duration_sec,
            cut_rhythm_class=cut_rhythm_class,  # type: ignore[arg-type]
        )

    def _detect_shot_boundaries(
        self,
        video_path: Path | str,
        duration_sec: Optional[float] = None,
    ) -> List[ShotBoundary]:
        """Detect shot cuts using PySceneDetect ContentDetector."""
        fallback_dur = duration_sec if duration_sec and duration_sec > 0.0 else 60.0
        default_palette = self._default_palette()

        if scenedetect is None or ContentDetector is None:
            return [
                ShotBoundary(
                    start_sec=0.0,
                    end_sec=fallback_dur,
                    duration_sec=fallback_dur,
                    dominant_palette=default_palette,
                )
            ]

        scenes = scenedetect.detect(
            str(video_path),
            ContentDetector(threshold=self.threshold, min_scene_len=self.min_scene_len),
        )
        if not scenes:
            return [
                ShotBoundary(
                    start_sec=0.0,
                    end_sec=fallback_dur,
                    duration_sec=fallback_dur,
                    dominant_palette=default_palette,
                )
            ]

        boundaries: List[ShotBoundary] = []
        for start_tc, end_tc in scenes:
            start_s = float(start_tc.get_seconds())
            end_s = float(end_tc.get_seconds())
            if end_s <= start_s:
                continue
            boundaries.append(
                ShotBoundary(
                    start_sec=start_s,
                    end_sec=end_s,
                    duration_sec=end_s - start_s,
                    dominant_palette=default_palette,
                )
            )

        if not boundaries:
            return [
                ShotBoundary(
                    start_sec=0.0,
                    end_sec=fallback_dur,
                    duration_sec=fallback_dur,
                    dominant_palette=default_palette,
                )
            ]
        return boundaries

    def _extract_palette(
        self,
        source: Union[Path, str, List[np.ndarray]],
        k: int = PALETTE_K,
    ) -> DominantPalette:
        """Compute k-means dominant colour palette in CIELAB space."""
        frames: List[np.ndarray] = []

        if isinstance(source, (str, Path)):
            if cv2 is None:
                return self._default_palette()
            cap = cv2.VideoCapture(str(source))
            if not cap.isOpened():
                cap.release()
                return self._default_palette()
            try:
                max_frames = 30
                step = max(1, self.frame_sample_rate)
                idx = 0
                while len(frames) < max_frames:
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        break
                    if idx % step == 0:
                        frames.append(frame)
                    idx += 1
            finally:
                cap.release()
        else:
            frames = source

        if not frames:
            return self._default_palette()

        # Convert BGR uint8 frames to RGB [0, 255] pixel array
        rgb_pixels_list = [f[:, :, ::-1].reshape(-1, 3) for f in frames if f.size > 0]
        if not rgb_pixels_list:
            return self._default_palette()

        pixels = np.vstack(rgb_pixels_list).astype(np.float64)
        # Subsample for speed & determinism
        if len(pixels) > 5000:
            step = len(pixels) // 5000
            pixels = pixels[::step]

        rgb_norm = np.clip(pixels / 255.0, 0.0, 1.0)
        sat_mean, val_mean = _compute_hsv_means(rgb_norm)

        n_clusters = min(k, len(pixels))
        if KMeans is not None:
            km = KMeans(n_clusters=n_clusters, n_init="auto", random_state=42)
            km.fit(pixels)
            centers_rgb = np.asarray(km.cluster_centers_, dtype=np.float64)
        else:
            # Deterministic fallback without scikit-learn
            indices = np.linspace(0, len(pixels) - 1, n_clusters, dtype=int)
            centers_rgb = pixels[indices]

        centers_rgb_norm = np.clip(centers_rgb / 255.0, 0.0, 1.0)
        lab_centroids = _rgb_to_lab_approx(centers_rgb_norm).tolist()
        hex_colors = [_rgb_to_hex(c) for c in centers_rgb]

        return DominantPalette(
            hex_colors=hex_colors,
            lab_centroids=[[float(x) for x in row] for row in lab_centroids],
            saturation_mean=sat_mean,
            brightness_mean=val_mean,
        )

    def _analyze_audio(self, video_path: Path | str) -> AudioProfile:
        """Extract audio track via FFmpeg and compute librosa acoustic features."""
        tmp_fd, tmp_wav = tempfile.mkstemp(suffix=".wav")
        os.close(tmp_fd)
        try:
            try:
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(video_path),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "22050",
                        tmp_wav,
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(f"FFmpeg audio extraction failed: {exc}") from exc

            if librosa is None:
                return AudioProfile(
                    bpm=120.0,
                    beat_times=[],
                    spectral_centroid_mean=2000.0,
                    zcr_mean=0.05,
                    energy_envelope=[],
                    tempo_stability=0.0,
                )

            y, sr = librosa.load(tmp_wav, sr=22050)
            tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
            tempo_arr = np.asarray(tempo, dtype=float)
            bpm = float(tempo_arr.flat[0]) if tempo_arr.size > 0 else 120.0
            if bpm <= 0.0:
                bpm = 120.0

            beat_times_raw = librosa.frames_to_time(beat_frames, sr=sr)
            beat_times = sorted(float(t) for t in beat_times_raw)

            centroid = librosa.feature.spectral_centroid(y=y, sr=sr)
            spectral_centroid_mean = float(np.mean(centroid)) if np.size(centroid) > 0 else 2000.0

            zcr = librosa.feature.zero_crossing_rate(y=y)
            zcr_mean = float(np.mean(zcr)) if np.size(zcr) > 0 else 0.05

            rms = librosa.feature.rms(y=y)
            rms_flat = np.asarray(rms).flatten()
            if len(rms_flat) > 0:
                stride = max(1, len(rms_flat) // 100)
                energy_envelope = [float(v) for v in rms_flat[::stride]]
            else:
                energy_envelope = []

            tempo_stability = float(np.std(np.diff(beat_times))) if len(beat_times) > 1 else 0.0

            return AudioProfile(
                bpm=min(bpm, 400.0),
                beat_times=beat_times,
                spectral_centroid_mean=max(0.0, spectral_centroid_mean),
                zcr_mean=max(0.0, zcr_mean),
                energy_envelope=energy_envelope,
                tempo_stability=max(0.0, tempo_stability),
            )
        finally:
            if os.path.exists(tmp_wav):
                os.unlink(tmp_wav)

    def _estimate_motion(self, video_path: Path | str) -> MotionProfile:
        """Estimate per-frame motion magnitude using FFmpeg mestimate filter."""
        proc = subprocess.run(
            [
                "ffmpeg",
                "-i",
                str(video_path),
                "-vf",
                "mestimate=method=epzs,metadata=print",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        values: List[float] = []
        for line in combined.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if "lavfi.mvdiff" in stripped:
                parts = stripped.split("=")
                if len(parts) > 1:
                    m = _FLOAT_RE.search(parts[-1])
                    if m:
                        values.append(abs(float(m.group(0))))
            else:
                # Also accept plain numeric lines (e.g. from unit test fixtures)
                try:
                    values.append(abs(float(stripped)))
                except ValueError:
                    continue

        if values:
            arr = np.asarray(values, dtype=float)
            mean_mag = float(np.mean(arr))
            peak_mag = max(float(np.percentile(arr, 90)), mean_mag)
        else:
            mean_mag = 0.0
            peak_mag = 0.0

        if mean_mag < 1.0:
            motion_class = "static"
        elif mean_mag < 5.0:
            motion_class = "gentle"
        elif mean_mag < 15.0:
            motion_class = "dynamic"
        else:
            motion_class = "frantic"

        return MotionProfile(
            mean_magnitude=mean_mag,
            peak_magnitude=peak_mag,
            motion_class=motion_class,  # type: ignore[arg-type]
        )

    @staticmethod
    def _classify_cut_rhythm(avg_shot_duration_sec: float) -> str:
        """Map average shot duration to a named cut rhythm class."""
        if avg_shot_duration_sec < 2.0:
            return "music-video"
        if avg_shot_duration_sec < 4.0:
            return "fast"
        if avg_shot_duration_sec < 8.0:
            return "moderate"
        return "slow"

    def _load_reference_frame(
        self,
        source_path: Union[Path, str],
        timestamp_sec: float = 0.0,
    ) -> np.ndarray:
        """Load a single BGR frame from an image file or video at `timestamp_sec`."""
        if cv2 is None:
            raise RuntimeError(
                "opencv-python is required for reference text extraction. "
                "Install via: pip install 'veas[creative]'"
            )
        p = Path(source_path)
        if p.suffix.lower() in _IMAGE_EXTENSIONS:
            frame = cv2.imread(str(p))
            if frame is None:
                raise ValueError(f"Failed to read reference image: {p}")
            return frame

        cap = cv2.VideoCapture(str(p))
        try:
            if timestamp_sec > 0.0:
                cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                raise ValueError(f"Failed to read frame at {timestamp_sec:.2f}s from {p}")
            return frame
        finally:
            cap.release()

    @staticmethod
    def _resolve_text_bbox(
        frame: np.ndarray,
        bbox: Optional[Tuple[int, int, int, int]],
    ) -> Tuple[int, int, int, int]:
        """Resolve explicit bbox or detect text ROI with lower-third safe fallback."""
        h, w = frame.shape[:2]
        if bbox is not None:
            x, y, bw, bh = bbox
            x = max(0, min(x, w - 1))
            y = max(0, min(y, h - 1))
            bw = max(1, min(bw, w - x))
            bh = max(1, min(bh, h - y))
            return x, y, bw, bh

        fallback = (
            int(round(0.1 * w)),
            int(round(0.72 * h)),
            max(1, int(round(0.8 * w))),
            max(1, int(round(0.2 * h))),
        )
        if cv2 is None:
            return fallback

        try:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, 80, 200)
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
            dilated = cv2.dilate(edges, kernel, iterations=1)
            contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best_box: Optional[Tuple[int, int, int, int]] = None
            best_area = 0
            frame_area = float(w * h)
            for cnt in contours:
                cx, cy, cw, ch = cv2.boundingRect(cnt)
                area = cw * ch
                if (
                    0.005 * frame_area <= area <= 0.6 * frame_area
                    and cw >= ch * 1.5
                    and area > best_area
                ):
                    best_area = area
                    best_box = (cx, cy, cw, ch)
            return best_box if best_box is not None else fallback
        except Exception:
            return fallback

    def extract_text_style(
        self,
        source_path: Union[Path, str],
        *,
        timestamp_sec: float = 0.0,
        bbox: Optional[Tuple[int, int, int, int]] = None,
    ) -> TextStyleProfile:
        """Extract dominant fill, pill, and stroke colors + layout from a reference frame."""
        frame = self._load_reference_frame(source_path, timestamp_sec=timestamp_sec)
        h, w = frame.shape[:2]
        x, y, bw, bh = self._resolve_text_bbox(frame, bbox)
        roi_bgr = frame[y : y + bh, x : x + bw]
        roi_rgb = roi_bgr[:, :, ::-1].reshape(-1, 3).astype(np.float64)

        if len(roi_rgb) == 0:
            return TextStyleProfile()

        k = min(3, len(roi_rgb))
        if KMeans is not None and k >= 2:
            km = KMeans(n_clusters=k, random_state=42, n_init=10)
            labels = km.fit_predict(roi_rgb)
            centers = km.cluster_centers_
            counts = np.bincount(labels, minlength=k)
            order = np.argsort(-counts)  # largest cluster first
            bg_rgb = centers[order[0]]
            fg_rgb = centers[order[1]]
            accent_rgb = centers[order[2]] if k >= 3 else None
        else:
            luma = 0.2126 * roi_rgb[:, 0] + 0.7152 * roi_rgb[:, 1] + 0.0722 * roi_rgb[:, 2]
            med = float(np.median(luma))
            bg_mask = luma <= med
            bg_rgb = np.mean(roi_rgb[bg_mask], axis=0) if np.any(bg_mask) else roi_rgb[0]
            fg_rgb = (
                np.mean(roi_rgb[~bg_mask], axis=0)
                if np.any(~bg_mask)
                else np.array([255.0, 255.0, 255.0])
            )
            accent_rgb = None

        fill_hex = _rgb_to_hex(fg_rgb)
        pill_hex = _rgb_to_hex(bg_rgb)
        stroke_hex = _rgb_to_hex(accent_rgb) if accent_rgb is not None else "#000000"
        stroke_width_px = 2

        # Contrast guard: ensure legible foreground against pill/stroke
        if _contrast_ratio(fg_rgb, bg_rgb) < 3.0:
            fg_luma = _relative_luminance(fg_rgb)
            stroke_hex = "#000000" if fg_luma >= 0.45 else "#FFFFFF"
            pill_hex = "#111111" if fg_luma >= 0.45 else "#F5F5F5"
            stroke_width_px = 3

        font_size_px = max(18, min(140, int(round(bh * 0.45))))
        rel_x = float(np.clip((x + bw / 2.0) / max(1, w), 0.0, 1.0))
        rel_y = float(np.clip((y + bh / 2.0) / max(1, h), 0.0, 1.0))

        return TextStyleProfile(
            fill_hex=fill_hex,
            stroke_hex=stroke_hex,
            stroke_width_px=stroke_width_px,
            pill_hex=pill_hex,
            pill_opacity=0.75,
            font_size_px=font_size_px,
            font_class="sans",
            relative_position=(round(rel_x, 3), round(rel_y, 3)),
        )

    def extract_text_cutout(
        self,
        source_path: Union[Path, str],
        output_path: Union[Path, str],
        *,
        timestamp_sec: float = 0.0,
        bbox: Optional[Tuple[int, int, int, int]] = None,
    ) -> Path:
        """Crop text ROI from reference frame, matte background, and save transparent RGBA PNG."""
        frame = self._load_reference_frame(source_path, timestamp_sec=timestamp_sec)
        x, y, bw, bh = self._resolve_text_bbox(frame, bbox)
        roi_bgr = frame[y : y + bh, x : x + bw]
        roi_rgb = roi_bgr[:, :, ::-1].astype(np.uint8)
        flat = roi_rgb.reshape(-1, 3).astype(np.float64)

        if KMeans is not None and len(flat) >= 2:
            km = KMeans(n_clusters=2, random_state=42, n_init=10)
            labels = km.fit_predict(flat).reshape(bh, bw)
            # Assume border pixels belong to background
            border_labels = np.concatenate(
                [labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]
            )
            bg_label = int(np.bincount(border_labels).argmax())
            alpha = np.where(labels != bg_label, 255, 0).astype(np.uint8)
        else:
            luma = 0.2126 * roi_rgb[:, :, 0] + 0.7152 * roi_rgb[:, :, 1] + 0.0722 * roi_rgb[:, :, 2]
            bg_luma = float(np.median(luma))
            alpha = np.where(np.abs(luma - bg_luma) > 25.0, 255, 0).astype(np.uint8)

        rgba = np.dstack([roi_rgb, alpha])
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if PILImage is not None:
            PILImage.fromarray(rgba, mode="RGBA").save(out_p, format="PNG")
        elif cv2 is not None:
            bgra = rgba[:, :, [2, 1, 0, 3]]
            cv2.imwrite(str(out_p), bgra)
        else:
            raise RuntimeError("Pillow or OpenCV is required to write RGBA PNG cutouts")
        return out_p
