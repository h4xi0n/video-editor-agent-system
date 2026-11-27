"""Integration tests for CREA-01 CLI command and Coordinator routing."""

import json
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import yaml
from click.testing import CliRunner

import veas.creative.reference_analyzer as ra_mod
from veas.cli.main import cli
from veas.core.coordinator import CoordinatorStateMachine, evaluate_routing_predicates
from veas.models.creative import CreativeStyleProfile, ReferenceAnalysis
from veas.models.handoff import HandoffBrief

pytestmark = pytest.mark.integration


class TestAnalyzeReferenceCLI:
    def _mock_scene(self, start_s: float, end_s: float):
        return (
            MagicMock(get_seconds=lambda: start_s),
            MagicMock(get_seconds=lambda: end_s),
        )

    def _run_with_mocks(self, tmp_path, monkeypatch, args):
        monkeypatch.chdir(tmp_path)
        video_file = tmp_path / "ref.mp4"
        video_file.write_bytes(b"fake-mp4")

        mock_sd = MagicMock()
        mock_sd.detect.return_value = [
            self._mock_scene(0.0, 4.0),
            self._mock_scene(4.0, 8.0),
            self._mock_scene(8.0, 12.0),
        ]
        mock_proc = MagicMock(returncode=0, stdout="2.5\n18.5\n35.0\n", stderr="")

        mock_librosa = MagicMock()
        mock_librosa.load.return_value = (np.zeros(16000), 22050)
        mock_librosa.beat.beat_track.return_value = (
            np.float64(120.0),
            np.array([10, 20, 30]),
        )
        mock_librosa.frames_to_time.return_value = np.array([0.5, 1.0, 1.5])
        mock_librosa.feature.spectral_centroid.return_value = np.array([[2200.0]])
        mock_librosa.feature.zero_crossing_rate.return_value = np.array([[0.08]])
        mock_librosa.feature.rms.return_value = np.array([[0.3, 0.6]])

        mock_cv2 = MagicMock()
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.side_effect = [(True, np.zeros((20, 20, 3), dtype=np.uint8))] * 5 + [
            (False, None)
        ]
        mock_cv2.VideoCapture.return_value = mock_cap

        with patch.object(ra_mod, "scenedetect", mock_sd), patch.object(
            ra_mod, "ContentDetector", MagicMock()
        ), patch("veas.creative.reference_analyzer.subprocess.run", return_value=mock_proc), patch.object(
            ra_mod, "librosa", mock_librosa
        ), patch.object(
            ra_mod, "cv2", mock_cv2
        ), patch.object(
            ra_mod, "KMeans", None
        ):
            runner = CliRunner()
            return runner.invoke(cli, ["analyze-reference", str(video_file), *args])

    def test_cli_json_and_style_profile(self, tmp_path, monkeypatch):
        result = self._run_with_mocks(
            tmp_path, monkeypatch, ["--output", "json", "--style-profile", "--task-id", "CREA-T1"]
        )
        assert result.exit_code == 0, result.output

        ref_file = tmp_path / ".veas" / "context" / "creative" / "CREA-T1.reference.json"
        style_file = tmp_path / ".veas" / "context" / "creative" / "CREA-T1.style.json"
        assert ref_file.exists()
        assert style_file.exists()

        ra = ReferenceAnalysis.model_validate(json.loads(ref_file.read_text(encoding="utf-8")))
        assert ra.audio.bpm == pytest.approx(120.0)
        assert len(ra.shot_boundaries) == 3

        csp = CreativeStyleProfile.model_validate(json.loads(style_file.read_text(encoding="utf-8")))
        assert csp.pacing_map.bpm == pytest.approx(120.0)

    def test_cli_yaml_output(self, tmp_path, monkeypatch):
        result = self._run_with_mocks(
            tmp_path, monkeypatch, ["--output", "yaml", "--style-profile", "--task-id", "CREA-T2"]
        )
        assert result.exit_code == 0, result.output

        ref_file = tmp_path / ".veas" / "context" / "creative" / "CREA-T2.reference.yaml"
        assert ref_file.exists()
        data = yaml.safe_load(ref_file.read_text(encoding="utf-8"))
        ra = ReferenceAnalysis.model_validate(data)
        assert len(ra.shot_boundaries) == 3


class TestCoordinatorCreativeRouting:
    def test_analyze_reference_routes_to_veas_ingest(self):
        brief = HandoffBrief(
            task_id="CREA-R1",
            target_agent="veas-coordinator",
            goal="Analyze reference",
            deliverable="ReferenceAnalysis",
            analyze_reference=True,
            reference_video_path="/tmp/ref.mp4",
        )
        assert evaluate_routing_predicates(brief) == "veas-ingest"

    def test_creative_grade_routes_to_veas_colorist(self):
        brief = HandoffBrief(
            task_id="CREA-R2",
            target_agent="veas-coordinator",
            goal="Creative color grade",
            deliverable="Graded video",
            creative_grade=True,
        )
        assert evaluate_routing_predicates(brief) == "veas-colorist"

    def test_transition_next_tier_forwards_creative_fields(self, tmp_path):
        machine = CoordinatorStateMachine(task_id="CREA-R3", workspace_root=tmp_path)
        machine.handoff = HandoffBrief(
            task_id="CREA-R3",
            tier="tier0",
            target_agent="veas-coordinator",
            goal="Coordinate",
            deliverable="Video",
            analyze_reference=True,
            creative_grade=True,
            reference_video_path="/tmp/ref.mp4",
        )
        machine.transition_next_tier("veas-ingest")
        assert machine.handoff.analyze_reference is True
        assert machine.handoff.creative_grade is True
        assert machine.handoff.reference_video_path == "/tmp/ref.mp4"
