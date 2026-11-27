"""Unit tests for ReferenceAnalyzer (all external I/O mocked)."""

import importlib
import subprocess
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

import veas.creative.reference_analyzer as ra_mod
from veas.creative.reference_analyzer import ReferenceAnalyzer
from veas.models.creative import (
    AudioProfile,
    DominantPalette,
    MotionProfile,
    ReferenceAnalysis,
    ShotBoundary,
)

pytestmark = pytest.mark.unit


class TestReferenceAnalyzerInit:
    def test_instantiation_no_args(self):
        ra = ReferenceAnalyzer()
        assert ra is not None

    def test_instantiation_with_config(self):
        ra = ReferenceAnalyzer(threshold=27.0, min_scene_len=15, frame_sample_rate=2, palette_k=4)
        assert ra.threshold == pytest.approx(27.0)
        assert ra.min_scene_len == 15
        assert ra.frame_sample_rate == 2
        assert ra.palette_k == 4


class TestDetectShotBoundaries:
    def test_returns_correct_count(self):
        mock_sd = MagicMock()
        mock_sd.detect.return_value = [
            (MagicMock(get_seconds=lambda: 0.0), MagicMock(get_seconds=lambda: 4.0)),
            (MagicMock(get_seconds=lambda: 4.0), MagicMock(get_seconds=lambda: 8.0)),
            (MagicMock(get_seconds=lambda: 8.0), MagicMock(get_seconds=lambda: 12.0)),
        ]
        with patch.object(ra_mod, "scenedetect", mock_sd), patch.object(
            ra_mod, "ContentDetector", MagicMock()
        ):
            analyzer = ReferenceAnalyzer()
            boundaries = analyzer._detect_shot_boundaries("/tmp/test.mp4")

        assert len(boundaries) == 3
        assert isinstance(boundaries[0], ShotBoundary)
        assert boundaries[0].start_sec == pytest.approx(0.0)
        assert boundaries[2].end_sec == pytest.approx(12.0)

    def test_empty_scenes_returns_single_full_boundary(self):
        mock_sd = MagicMock()
        mock_sd.detect.return_value = []
        with patch.object(ra_mod, "scenedetect", mock_sd), patch.object(
            ra_mod, "ContentDetector", MagicMock()
        ):
            analyzer = ReferenceAnalyzer()
            boundaries = analyzer._detect_shot_boundaries("/tmp/test.mp4", duration_sec=30.0)

        assert len(boundaries) == 1
        assert boundaries[0].start_sec == pytest.approx(0.0)
        assert boundaries[0].end_sec == pytest.approx(30.0)


class TestExtractPalette:
    def _make_mock_capture(self, frame_count=10):
        fake_frame = np.zeros((40, 40, 3), dtype=np.uint8)
        fake_frame[:, :, 0] = 255
        fake_frame[:, :, 1] = 100
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.side_effect = [(True, fake_frame)] * frame_count + [(False, None)]
        return mock_cap

    def test_returns_dominant_palette_with_5_colors(self):
        mock_cv2 = MagicMock()
        mock_cv2.VideoCapture.return_value = self._make_mock_capture()
        mock_km = MagicMock()
        mock_km.return_value.cluster_centers_ = np.array(
            [
                [255, 107, 53],
                [0, 78, 137],
                [26, 147, 111],
                [198, 216, 175],
                [241, 143, 1],
            ],
            dtype=np.float64,
        )
        with patch.object(ra_mod, "cv2", mock_cv2), patch.object(ra_mod, "KMeans", mock_km):
            analyzer = ReferenceAnalyzer()
            palette = analyzer._extract_palette("/tmp/test.mp4")

        assert isinstance(palette, DominantPalette)
        assert len(palette.hex_colors) == 5
        for color in palette.hex_colors:
            assert color.startswith("#")
            assert len(color) == 7

    def test_extract_palette_from_frame_list_without_kmeans(self):
        frames = [np.full((10, 10, 3), 128, dtype=np.uint8)]
        with patch.object(ra_mod, "KMeans", None):
            analyzer = ReferenceAnalyzer()
            palette = analyzer._extract_palette(frames, k=3)
        assert len(palette.hex_colors) == 3

    def test_extract_palette_unopened_capture_returns_default(self):
        mock_cv2 = MagicMock()
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = False
        mock_cv2.VideoCapture.return_value = mock_cap
        with patch.object(ra_mod, "cv2", mock_cv2):
            analyzer = ReferenceAnalyzer()
            palette = analyzer._extract_palette("/tmp/test.mp4")
        assert palette.hex_colors == ["#808080"]


class TestAnalyzeAudio:
    def test_bpm_extracted_correctly(self):
        mock_proc = MagicMock(returncode=0)
        mock_librosa = MagicMock()
        mock_librosa.load.return_value = (np.zeros(16000), 22050)
        mock_librosa.beat.beat_track.return_value = (np.float64(120.0), np.array([10, 20, 30]))
        mock_librosa.frames_to_time.return_value = np.array([0.5, 1.0, 1.5])
        mock_librosa.feature.spectral_centroid.return_value = np.array([[2200.0]])
        mock_librosa.feature.zero_crossing_rate.return_value = np.array([[0.08]])
        mock_librosa.feature.rms.return_value = np.array([[0.2, 0.4, 0.6]])

        with patch("veas.creative.reference_analyzer.subprocess.run", return_value=mock_proc) as mock_sub, patch.object(
            ra_mod, "librosa", mock_librosa
        ):
            analyzer = ReferenceAnalyzer()
            profile = analyzer._analyze_audio("/tmp/test.mp4")

        assert isinstance(profile, AudioProfile)
        assert profile.bpm == pytest.approx(120.0, abs=0.5)
        assert profile.beat_times == [0.5, 1.0, 1.5]
        called_cmd = mock_sub.call_args_list[0][0][0]
        assert "ffmpeg" in called_cmd[0].lower()
        assert "-vn" in called_cmd

    def test_ffmpeg_failure_raises_runtime_error(self):
        with patch(
            "veas.creative.reference_analyzer.subprocess.run",
            side_effect=subprocess.CalledProcessError(1, "ffmpeg"),
        ):
            analyzer = ReferenceAnalyzer()
            with pytest.raises(RuntimeError):
                analyzer._analyze_audio("/tmp/test.mp4")


class TestEstimateMotion:
    @pytest.mark.parametrize(
        "stdout,expected_class",
        [
            ("0.2\n0.4\n0.5\n", "static"),
            ("2.0\n3.0\n4.0\n", "gentle"),
            ("8.0\n10.0\n12.0\n", "dynamic"),
            ("20.0\n35.0\n42.0\n", "frantic"),
        ],
    )
    def test_motion_classification_tiers(self, stdout, expected_class):
        mock_proc = MagicMock(returncode=0, stdout=stdout, stderr="")
        with patch("veas.creative.reference_analyzer.subprocess.run", return_value=mock_proc):
            analyzer = ReferenceAnalyzer()
            motion = analyzer._estimate_motion("/tmp/test.mp4")

        assert isinstance(motion, MotionProfile)
        assert motion.motion_class == expected_class
        assert motion.peak_magnitude >= motion.mean_magnitude

    def test_empty_motion_output_defaults_static(self):
        mock_proc = MagicMock(returncode=0, stdout="", stderr="lavfi.mvdiff=0.5\n")
        with patch("veas.creative.reference_analyzer.subprocess.run", return_value=mock_proc):
            analyzer = ReferenceAnalyzer()
            motion = analyzer._estimate_motion("/tmp/test.mp4")
        assert motion.motion_class == "static"


class TestAnalyzeFullAndFallback:
    def test_missing_file_raises_file_not_found(self, tmp_path):
        analyzer = ReferenceAnalyzer()
        with pytest.raises(FileNotFoundError):
            analyzer.analyze(tmp_path / "nonexistent.mp4")

    def test_full_analyze_pipeline_mocked(self, tmp_path):
        dummy_video = tmp_path / "ref.mp4"
        dummy_video.write_bytes(b"fake")

        mock_proc = MagicMock(returncode=0, stdout="10.0\n12.0\n", stderr="")
        with patch("veas.creative.reference_analyzer.subprocess.run", return_value=mock_proc), patch.object(
            ra_mod, "scenedetect", None
        ), patch.object(ra_mod, "cv2", None), patch.object(ra_mod, "librosa", None):
            analyzer = ReferenceAnalyzer()
            result = analyzer.analyze(dummy_video)

        assert isinstance(result, ReferenceAnalysis)
        assert result.audio.bpm == pytest.approx(120.0)
        assert result.cut_rhythm_class == "slow"

    def test_scenedetect_and_librosa_import_fallback(self):
        with patch.dict("sys.modules", {"scenedetect": None, "librosa": None}):
            importlib.reload(ra_mod)
            analyzer = ra_mod.ReferenceAnalyzer()
            boundaries = analyzer._detect_shot_boundaries("/tmp/x.mp4", duration_sec=45.0)
            assert len(boundaries) == 1
            assert boundaries[0].end_sec == pytest.approx(45.0)

            with patch("veas.creative.reference_analyzer.subprocess.run", return_value=MagicMock(returncode=0)):
                audio = analyzer._analyze_audio("/tmp/x.mp4")
            assert audio.bpm == pytest.approx(120.0)
        importlib.reload(ra_mod)

    @pytest.mark.parametrize(
        "avg_dur,expected",
        [(1.5, "music-video"), (3.0, "fast"), (6.0, "moderate"), (10.0, "slow")],
    )
    def test_classify_cut_rhythm(self, avg_dur, expected):
        assert ReferenceAnalyzer._classify_cut_rhythm(avg_dur) == expected
