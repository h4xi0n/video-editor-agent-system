"""Conditional, focus-aware aspect-ratio crop analyzer (100% local OSS)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import List, Literal, Optional, Tuple

import numpy as np

from veas.models.creative import CropAnalysisResult, CropKeyframe, CropWindow

CropBackend = Literal["auto", "yolo", "saliency"]
CropSource = Literal["yolo", "face", "saliency", "center", "cropdetect"]

try:
    from scipy.ndimage import sobel as _scipy_sobel
except ImportError:  # pragma: no cover
    _scipy_sobel = None


def parse_aspect_ratio(target_ar: str) -> float:
    """Parse '9:16', '4:5', '1:1', '16:9', or decimal string into width/height float."""
    cleaned = target_ar.strip()
    if ":" in cleaned:
        parts = cleaned.split(":", 1)
        w = float(parts[0].strip())
        h = float(parts[1].strip())
        if w <= 0 or h <= 0:
            raise ValueError(f"Invalid aspect ratio '{target_ar}': dimensions must be > 0")
        return w / h
    val = float(cleaned)
    if val <= 0:
        raise ValueError(f"Invalid aspect ratio '{target_ar}': must be > 0")
    return val


def is_crop_required(
    src_w: int,
    src_h: int,
    target_ar: str,
    tolerance: float = 0.02,
) -> bool:
    """Return True only when |src_ar - dst_ar| / dst_ar > tolerance."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError("Source dimensions must be > 0")
    src_ar = src_w / src_h
    dst_ar = parse_aspect_ratio(target_ar)
    return abs(src_ar - dst_ar) / dst_ar > tolerance


def _even_floor(val: int, max_val: int) -> int:
    """Round down to nearest positive even integer <= max_val."""
    clamped = min(max(2, val), max_val)
    even = clamped - (clamped % 2)
    return max(2, even)


def _even_round(val: float, max_val: int) -> int:
    """Round to nearest positive even integer <= max_val."""
    rounded = int(round(val / 2.0) * 2)
    return min(max(2, rounded), max_val - (max_val % 2))


class CropAnalyzer:
    """Conditional, focus-aware aspect-ratio crop analyzer (100% local OSS)."""

    def _probe_dimensions(self, video_path: Path) -> Tuple[int, int, float]:
        """Probe source width, height, and duration via ffprobe."""
        ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,duration",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ]
        try:
            out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
            data = json.loads(out)
            streams = data.get("streams") or [{}]
            s = streams[0]
            fmt = data.get("format") or {}
            w = int(s.get("width", 1920))
            h = int(s.get("height", 1080))
            dur = float(s.get("duration") or fmt.get("duration") or 5.0)
            return w, h, max(0.1, dur)
        except Exception:
            return 1920, 1080, 5.0

    def _extract_frames_pyav(
        self,
        video_path: Path,
        sample_fps: float,
        src_w: int,
        src_h: int,
        target_w: int = 320,
    ) -> List[Tuple[float, np.ndarray]]:
        """Decode downscaled grayscale frames via PyAV fast-path."""
        try:
            import av  # type: ignore[import-not-found]
        except ImportError:
            return []

        scaled_h = max(2, int(round(target_w * src_h / src_w)))
        scaled_h -= scaled_h % 2
        step_sec = 1.0 / max(0.1, sample_fps)
        frames: List[Tuple[float, np.ndarray]] = []
        next_ts = 0.0
        try:
            with av.open(str(video_path)) as container:
                stream = container.streams.video[0]
                time_base = float(stream.time_base) if stream.time_base else 1.0
                for frame in container.decode(stream):
                    ts = float(frame.pts * time_base) if frame.pts is not None else next_ts
                    if ts + 1e-6 < next_ts:
                        continue
                    reformatted = frame.reformat(width=target_w, height=scaled_h, format="gray")
                    arr = reformatted.to_ndarray()
                    frames.append((round(ts, 3), arr))
                    next_ts = ts + step_sec
        except Exception:
            return []
        return frames

    def _extract_gray_frames(
        self,
        video_path: Path,
        sample_fps: float,
        src_w: int,
        src_h: int,
        target_w: int = 320,
    ) -> List[Tuple[float, np.ndarray]]:
        """Decode downscaled grayscale frames via FFmpeg rawvideo pipe."""
        ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
        scaled_h = max(2, int(round(target_w * src_h / src_w)))
        scaled_h -= scaled_h % 2
        cmd = [
            ffmpeg_bin,
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"fps={sample_fps},scale={target_w}:{scaled_h}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "pipe:1",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, check=True)
        except Exception:
            return []

        frame_size = target_w * scaled_h
        if frame_size <= 0 or len(proc.stdout) < frame_size:
            return []

        n_frames = len(proc.stdout) // frame_size
        frames: List[Tuple[float, np.ndarray]] = []
        for idx in range(n_frames):
            chunk = proc.stdout[idx * frame_size : (idx + 1) * frame_size]
            arr = np.frombuffer(chunk, dtype=np.uint8).reshape((scaled_h, target_w))
            frames.append((round(idx / max(0.1, sample_fps), 3), arr))
        return frames

    def _detect_focus_in_frame(
        self,
        gray: np.ndarray,
        prev_gray: Optional[np.ndarray],
    ) -> Tuple[float, float, float, Literal["face", "saliency", "center"]]:
        """Detect normalized (cx, cy) focus center in [0, 1] using cv2 or NumPy saliency."""
        h, w = gray.shape[:2]

        # Priority 1: Optional OpenCV Haar cascade face detection
        try:
            import cv2  # type: ignore[import-not-found]

            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            classifier = cv2.CascadeClassifier(cascade_path)
            if not classifier.empty():
                faces = classifier.detectMultiScale(
                    gray, scaleFactor=1.1, minNeighbors=4, minSize=(20, 20)
                )
                if len(faces) > 0:
                    areas = [float(fw * fh) for (_fx, _fy, fw, fh) in faces]
                    total_area = sum(areas)
                    cx_px = sum((fx + fw / 2.0) * a for (fx, _fy, fw, _fh), a in zip(faces, areas)) / total_area
                    # 10% upward headroom bias
                    cy_px = sum((fy + fh * 0.40) * a for (_fx, fy, _fw, fh), a in zip(faces, areas)) / total_area
                    return (
                        float(np.clip(cx_px / w, 0.0, 1.0)),
                        float(np.clip(cy_px / h, 0.0, 1.0)),
                        0.9,
                        "face",
                    )
        except Exception:
            pass

        # Priority 2: Pure NumPy / SciPy motion + edge saliency
        gray_f = gray.astype(np.float32)
        if _scipy_sobel is not None:
            sx = _scipy_sobel(gray_f, axis=1)
            sy = _scipy_sobel(gray_f, axis=0)
        else:  # pragma: no cover
            sy, sx = np.gradient(gray_f)
        edge_energy = np.hypot(sx, sy)
        edge_max = float(edge_energy.max())
        edge_norm = edge_energy / edge_max if edge_max > 1e-6 else np.zeros_like(edge_energy)

        if prev_gray is not None and prev_gray.shape == gray.shape:
            motion_energy = np.abs(gray_f - prev_gray.astype(np.float32))
            mot_max = float(motion_energy.max())
            mot_norm = motion_energy / mot_max if mot_max > 1e-6 else np.zeros_like(motion_energy)
            saliency = 0.6 * mot_norm + 0.4 * edge_norm
        else:
            saliency = edge_norm

        total_sal = float(saliency.sum())
        if total_sal <= 1e-6:
            return 0.5, 0.5, 0.5, "center"

        ys, xs = np.mgrid[0:h, 0:w]
        cx_px = float((xs * saliency).sum() / total_sal)
        cy_px = float((ys * saliency).sum() / total_sal)
        return (
            float(np.clip(cx_px / w, 0.0, 1.0)),
            float(np.clip(cy_px / h, 0.0, 1.0)),
            0.7,
            "saliency",
        )

    def _detect_focus_yolo(
        self,
        frames: List[Tuple[float, np.ndarray]],
        yolo_model: str = "yolo11n.pt",
        yolo_conf: float = 0.25,
    ) -> List[Tuple[float, float, float, float, CropSource]]:
        """Detect focus using ultralytics YOLO + ByteTrack with primary-track selection."""
        from ultralytics import YOLO  # type: ignore[import-not-found]

        model = YOLO(yolo_model)
        per_frame_dets: List[List[Tuple[Optional[int], float, float, float, float]]] = []
        track_stats: dict[int, List[Tuple[int, float, float, float]]] = {}

        for frame_idx, (_ts, gray) in enumerate(frames):
            img = np.stack([gray, gray, gray], axis=-1) if gray.ndim == 2 else gray
            results = model.track(
                img,
                persist=True,
                tracker="bytetrack.yaml",
                conf=yolo_conf,
                verbose=False,
            )
            dets: List[Tuple[Optional[int], float, float, float, float]] = []
            if results and getattr(results[0], "boxes", None) is not None:
                boxes = results[0].boxes
                xywhn_raw = getattr(boxes, "xywhn", None)
                conf_raw = getattr(boxes, "conf", None)
                id_raw = getattr(boxes, "id", None)
                if xywhn_raw is not None and len(xywhn_raw) > 0:
                    xywhn = np.asarray(xywhn_raw.cpu() if hasattr(xywhn_raw, "cpu") else xywhn_raw)
                    confs = (
                        np.asarray(conf_raw.cpu() if hasattr(conf_raw, "cpu") else conf_raw)
                        if conf_raw is not None
                        else np.ones(len(xywhn), dtype=float)
                    )
                    ids = (
                        np.asarray(id_raw.cpu() if hasattr(id_raw, "cpu") else id_raw)
                        if id_raw is not None
                        else None
                    )
                    for i, box in enumerate(xywhn):
                        cx_n = float(np.clip(box[0], 0.0, 1.0))
                        cy_n = float(np.clip(box[1], 0.0, 1.0))
                        area_n = float(max(0.0, box[2] * box[3]))
                        conf_v = float(np.clip(confs[i], 0.0, 1.0))
                        tid = int(ids[i]) if ids is not None else None
                        dets.append((tid, cx_n, cy_n, area_n, conf_v))
                        if tid is not None:
                            track_stats.setdefault(tid, []).append((frame_idx, cx_n, cy_n, area_n))
            per_frame_dets.append(dets)

        n_frames = max(1, len(frames))
        track_scores: dict[int, float] = {}
        for tid, obs in track_stats.items():
            mean_area = sum(o[3] for o in obs) / len(obs)
            persistence = len({o[0] for o in obs}) / n_frames
            mean_cx = sum(o[1] for o in obs) / len(obs)
            mean_cy = sum(o[2] for o in obs) / len(obs)
            dist = float(np.hypot(mean_cx - 0.5, mean_cy - 0.5))
            center_proximity = max(0.0, 1.0 - min(1.0, dist / 0.70710678))
            track_scores[tid] = mean_area * persistence * (0.5 + 0.5 * center_proximity)

        primary_id = max(track_scores, key=lambda k: track_scores[k]) if track_scores else None

        raw_points: List[Tuple[float, float, float, float, CropSource]] = []
        prev_gray: Optional[np.ndarray] = None
        for (ts, gray), dets in zip(frames, per_frame_dets):
            chosen: Optional[Tuple[Optional[int], float, float, float, float]] = None
            if primary_id is not None:
                for d in dets:
                    if d[0] == primary_id:
                        chosen = d
                        break
            if chosen is None and dets:
                chosen = max(
                    dets,
                    key=lambda d: track_scores.get(d[0], d[3] * d[4]) if d[0] is not None else d[3] * d[4],
                )
            if chosen is not None:
                raw_points.append((ts, chosen[1], chosen[2], chosen[4], "yolo"))
            else:
                cx_norm, cy_norm, conf, src_kind = self._detect_focus_in_frame(gray, prev_gray)
                raw_points.append((ts, cx_norm, cy_norm, conf, src_kind))
            prev_gray = gray
        return raw_points

    def _smooth_and_clamp(
        self,
        raw_points: List[Tuple[float, float, float, float, CropSource]],
        src_w: int,
        src_h: int,
        crop_w: int,
        crop_h: int,
        ema_alpha: float = 0.2,
        deadband_ratio: float = 0.02,
    ) -> List[CropKeyframe]:
        """Apply EMA smoothing, deadband hysteresis, and strict pixel clamping."""
        if not raw_points:
            return []

        max_x = max(0, src_w - crop_w)
        max_y = max(0, src_h - crop_h)
        deadband_x = deadband_ratio * src_w
        deadband_y = deadband_ratio * src_h

        keyframes: List[CropKeyframe] = []
        ema_x: Optional[float] = None
        ema_y: Optional[float] = None
        locked_x: Optional[float] = None
        locked_y: Optional[float] = None

        for ts, cx_norm, cy_norm, conf, source in raw_points:
            target_x = float(np.clip(cx_norm * src_w - crop_w / 2.0, 0.0, float(max_x)))
            target_y = float(np.clip(cy_norm * src_h - crop_h / 2.0, 0.0, float(max_y)))

            if ema_x is None or ema_y is None:
                ema_x, ema_y = target_x, target_y
                locked_x, locked_y = target_x, target_y
            else:
                ema_x = ema_alpha * target_x + (1.0 - ema_alpha) * ema_x
                ema_y = ema_alpha * target_y + (1.0 - ema_alpha) * ema_y
                if abs(ema_x - locked_x) >= deadband_x:
                    locked_x = ema_x
                if abs(ema_y - locked_y) >= deadband_y:
                    locked_y = ema_y

            clamped_x = int(max(0, min(max_x, round(locked_x))))
            clamped_y = int(max(0, min(max_y, round(locked_y))))
            keyframes.append(
                CropKeyframe(
                    timestamp_sec=ts,
                    x=clamped_x,
                    y=clamped_y,
                    confidence=conf,
                    source=source,
                )
            )

        return keyframes

    def analyze_crop(
        self,
        video_path: Path,
        target_aspect_ratio: str = "9:16",
        *,
        tolerance: float = 0.02,
        sample_fps: float = 2.0,
        ema_alpha: float = 0.2,
        deadband_ratio: float = 0.02,
        static_variance_threshold_px: int = 24,
        backend: CropBackend = "auto",
        yolo_model: str = "yolo11n.pt",
        yolo_conf: float = 0.25,
    ) -> CropAnalysisResult:
        """Analyze video aspect ratio and subject focus to produce a CropAnalysisResult."""
        src_w, src_h, _dur = self._probe_dimensions(video_path)

        if not is_crop_required(src_w, src_h, target_aspect_ratio, tolerance=tolerance):
            return CropAnalysisResult(
                source_path=str(video_path),
                source_width=src_w,
                source_height=src_h,
                target_aspect_ratio=target_aspect_ratio,
                crop_required=False,
                mode="identity",
                window=CropWindow(x=0, y=0, width=src_w, height=src_h),
                keyframes=[],
                mean_confidence=1.0,
                ffmpeg_filter=None,
            )

        src_ar = src_w / src_h
        dst_ar = parse_aspect_ratio(target_aspect_ratio)
        if src_ar > dst_ar:
            crop_h = _even_floor(src_h, src_h)
            crop_w = _even_round(crop_h * dst_ar, src_w)
        else:
            crop_w = _even_floor(src_w, src_w)
            crop_h = _even_round(crop_w / dst_ar, src_h)

        frames = self._extract_frames_pyav(
            video_path, sample_fps=sample_fps, src_w=src_w, src_h=src_h
        )
        if not frames:
            frames = self._extract_gray_frames(
                video_path, sample_fps=sample_fps, src_w=src_w, src_h=src_h
            )
        if not frames:
            center_x = max(0, (src_w - crop_w) // 2)
            center_y = max(0, (src_h - crop_h) // 2)
            kf = CropKeyframe(
                timestamp_sec=0.0,
                x=center_x,
                y=center_y,
                confidence=0.5,
                source="center",
            )
            res = CropAnalysisResult(
                source_path=str(video_path),
                source_width=src_w,
                source_height=src_h,
                target_aspect_ratio=target_aspect_ratio,
                crop_required=True,
                mode="static",
                window=CropWindow(x=center_x, y=center_y, width=crop_w, height=crop_h),
                keyframes=[kf],
                mean_confidence=0.5,
            )
            return res.model_copy(update={"ffmpeg_filter": self.build_crop_filter(res)})

        raw_points: List[Tuple[float, float, float, float, CropSource]] = []
        if backend == "yolo":
            try:
                raw_points = self._detect_focus_yolo(
                    frames, yolo_model=yolo_model, yolo_conf=yolo_conf
                )
            except ImportError as exc:
                raise ImportError("ultralytics is required when backend='yolo'") from exc
        elif backend == "auto":
            try:
                raw_points = self._detect_focus_yolo(
                    frames, yolo_model=yolo_model, yolo_conf=yolo_conf
                )
            except ImportError:
                raw_points = []

        if not raw_points:
            prev_gray: Optional[np.ndarray] = None
            for ts, gray in frames:
                cx_norm, cy_norm, conf, src_kind = self._detect_focus_in_frame(gray, prev_gray)
                raw_points.append((ts, cx_norm, cy_norm, conf, src_kind))
                prev_gray = gray

        keyframes = self._smooth_and_clamp(
            raw_points,
            src_w=src_w,
            src_h=src_h,
            crop_w=crop_w,
            crop_h=crop_h,
            ema_alpha=ema_alpha,
            deadband_ratio=deadband_ratio,
        )

        xs = [k.x for k in keyframes]
        ys = [k.y for k in keyframes]
        x_span = max(xs) - min(xs) if xs else 0
        y_span = max(ys) - min(ys) if ys else 0
        mode: Literal["static", "keyframed"] = (
            "static"
            if len(keyframes) <= 1 or max(x_span, y_span) < static_variance_threshold_px
            else "keyframed"
        )

        rep_x = int(round(sum(xs) / len(xs))) if mode == "static" and xs else keyframes[0].x
        rep_y = int(round(sum(ys) / len(ys))) if mode == "static" and ys else keyframes[0].y
        rep_x = max(0, min(src_w - crop_w, rep_x))
        rep_y = max(0, min(src_h - crop_h, rep_y))
        mean_conf = round(sum(k.confidence for k in keyframes) / len(keyframes), 3)

        res = CropAnalysisResult(
            source_path=str(video_path),
            source_width=src_w,
            source_height=src_h,
            target_aspect_ratio=target_aspect_ratio,
            crop_required=True,
            mode=mode,
            window=CropWindow(x=rep_x, y=rep_y, width=crop_w, height=crop_h),
            keyframes=keyframes,
            mean_confidence=mean_conf,
        )
        return res.model_copy(update={"ffmpeg_filter": self.build_crop_filter(res)})

    def build_crop_filter(self, result: CropAnalysisResult) -> Optional[str]:
        """Compile a CropAnalysisResult into an FFmpeg crop filter string, or None."""
        if not result.crop_required:
            return None

        w = result.window.width
        h = result.window.height
        if result.mode == "static" or len(result.keyframes) <= 1:
            return f"crop={w}:{h}:{result.window.x}:{result.window.y}"

        # Piecewise-linear interpolation for keyframed panning
        kfs = result.keyframes
        x_expr = str(kfs[-1].x)
        for idx in range(len(kfs) - 2, -1, -1):
            k0 = kfs[idx]
            k1 = kfs[idx + 1]
            dt = max(0.001, k1.timestamp_sec - k0.timestamp_sec)
            dx = k1.x - k0.x
            seg_expr = f"{k0.x}+({dx})*(t-{k0.timestamp_sec:.3f})/{dt:.3f}"
            x_expr = f"if(between(t,{k0.timestamp_sec:.3f},{k1.timestamp_sec:.3f}),{seg_expr},{x_expr})"

        return f"crop={w}:{h}:'{x_expr}':{result.window.y}"
