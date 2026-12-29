"""FCPXML v1.10 NLE interchange exporter for VEAS TimelineEDL."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Dict, Optional

from veas.models.edl import TimelineEDL


def _sec_to_rational(seconds: float, fps: float) -> str:
    """Format *seconds* as an FCPXML rational time string (e.g. '3003/30000s' or '5/1s')."""
    if seconds <= 0.0:
        return "0s"
    # Snap to frame grid when possible for clean NLE rational values
    fps_frac = Fraction(fps).limit_denominator(1001)
    frames = round(seconds * float(fps_frac))
    rational = Fraction(frames) / fps_frac
    return f"{rational.numerator}/{rational.denominator}s"


def export_fcpxml(
    edl: TimelineEDL,
    output_path: Optional[Path] = None,
    *,
    project_name: Optional[str] = None,
) -> str:
    """Export *edl* to an FCPXML v1.10 string (and optionally write to *output_path*)."""
    proj_name = project_name or edl.task_id
    fps_frac = Fraction(edl.target_fps).limit_denominator(1001)
    frame_duration = f"{fps_frac.denominator}/{fps_frac.numerator}s"

    root = ET.Element("fcpxml", attrib={"version": "1.10"})
    resources = ET.SubElement(root, "resources")

    format_id = "r1"
    ET.SubElement(
        resources,
        "format",
        attrib={
            "id": format_id,
            "name": f"FFVideoFormat{edl.target_height}p{int(round(edl.target_fps))}",
            "frameDuration": frame_duration,
            "width": str(edl.target_width),
            "height": str(edl.target_height),
        },
    )

    # Deduplicate source assets by resolved path
    asset_ids: Dict[str, str] = {}
    next_asset_idx = 2
    for seg in edl.segments:
        src_key = str(seg.source_path)
        if src_key not in asset_ids:
            aid = f"r{next_asset_idx}"
            next_asset_idx += 1
            asset_ids[src_key] = aid
            asset_el = ET.SubElement(
                resources,
                "asset",
                attrib={
                    "id": aid,
                    "name": seg.source_path.name,
                    "src": seg.source_path.resolve().as_uri()
                    if seg.source_path.is_absolute()
                    else f"file://{seg.source_path}",
                    "hasVideo": "1",
                    "hasAudio": "0" if seg.audio_mode == "mute" else "1",
                    "format": format_id,
                },
            )
            ET.SubElement(
                asset_el,
                "media-rep",
                attrib={
                    "kind": "original-media",
                    "src": asset_el.attrib["src"],
                },
            )

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", attrib={"name": proj_name})
    project = ET.SubElement(event, "project", attrib={"name": proj_name})

    total_timeline_dur = sum(
        (seg.out_point_sec - seg.in_point_sec) / seg.speed_factor for seg in edl.segments
    )
    sequence = ET.SubElement(
        project,
        "sequence",
        attrib={
            "format": format_id,
            "duration": _sec_to_rational(total_timeline_dur, edl.target_fps),
            "tcStart": "0s",
            "tcFormat": "NDF",
        },
    )
    spine = ET.SubElement(sequence, "spine")

    offset_sec = 0.0
    for seg in edl.segments:
        src_dur = seg.out_point_sec - seg.in_point_sec
        tl_dur = src_dur / seg.speed_factor
        clip = ET.SubElement(
            spine,
            "asset-clip",
            attrib={
                "name": seg.segment_id,
                "ref": asset_ids[str(seg.source_path)],
                "offset": _sec_to_rational(offset_sec, edl.target_fps),
                "start": _sec_to_rational(seg.in_point_sec, edl.target_fps),
                "duration": _sec_to_rational(tl_dur, edl.target_fps),
                "format": format_id,
            },
        )
        if seg.speed_factor != 1.0:
            time_map = ET.SubElement(clip, "timeMap")
            ET.SubElement(
                time_map,
                "timept",
                attrib={
                    "time": "0s",
                    "value": _sec_to_rational(seg.in_point_sec, edl.target_fps),
                    "interp": "linear",
                },
            )
            ET.SubElement(
                time_map,
                "timept",
                attrib={
                    "time": _sec_to_rational(tl_dur, edl.target_fps),
                    "value": _sec_to_rational(seg.out_point_sec, edl.target_fps),
                    "interp": "linear",
                },
            )
        offset_sec += tl_dur

    ET.indent(root, space="  ")
    xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(
        root, encoding="unicode"
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(xml_str, encoding="utf-8")
    return xml_str
