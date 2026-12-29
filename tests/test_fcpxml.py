"""Tests for FCPXML v1.10 NLE interchange export."""

import xml.etree.ElementTree as ET
from pathlib import Path

from click.testing import CliRunner

from veas.cli.main import cli
from veas.models.edl import TimelineEDL, VideoSegment


def test_export_fcpxml_structure_and_timemap(tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    edl = TimelineEDL(
        task_id="fcpxml_test",
        target_width=1920,
        target_height=1080,
        target_fps=30.0,
        segments=[
            VideoSegment(
                segment_id="seg_1",
                source_path=src,
                in_point_sec=0.0,
                out_point_sec=3.0,
                speed_factor=1.0,
            ),
            VideoSegment(
                segment_id="seg_2",
                source_path=src,
                in_point_sec=3.0,
                out_point_sec=7.0,
                speed_factor=2.0,
            ),
        ],
    )
    out_file = tmp_path / "out.fcpxml"
    xml_str = edl.to_fcpxml(output_path=out_file, project_name="MyProject")
    assert out_file.exists()
    assert 'version="1.10"' in xml_str

    root = ET.fromstring(xml_str.split("<!DOCTYPE fcpxml>\n", 1)[1])
    assert root.tag == "fcpxml"
    assert len(root.findall("./resources/asset")) == 1  # deduplicated
    clips = root.findall(".//spine/asset-clip")
    assert len(clips) == 2
    assert clips[0].find("timeMap") is None
    assert clips[1].find("timeMap") is not None


def test_cli_export_fcpxml(tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    edl = TimelineEDL(
        task_id="cli_fcpxml",
        segments=[
            VideoSegment(
                segment_id="seg_1",
                source_path=src,
                in_point_sec=0.0,
                out_point_sec=2.0,
            )
        ],
    )
    edl_path = tmp_path / "edl.json"
    edl_path.write_text(edl.model_dump_json(), encoding="utf-8")
    out_xml = tmp_path / "timeline.fcpxml"

    runner = CliRunner()
    res = runner.invoke(cli, ["export-fcpxml", str(edl_path), "-o", str(out_xml)])
    assert res.exit_code == 0, res.output
    assert out_xml.exists()
    assert "<fcpxml" in out_xml.read_text(encoding="utf-8")
