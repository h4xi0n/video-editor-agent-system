"""Unit tests for opt-in pure-FFmpeg EffectsEngine (VEAS-03)."""

import pytest
from pydantic import ValidationError

from veas.creative.effects_engine import EffectsEngine
from veas.models.creative import EffectDirective, EffectsPlan


def test_effects_disabled_returns_empty_plan():
    """Opt-in gate: enabled=False returns empty directives even if presets are passed."""
    engine = EffectsEngine()
    plan = engine.plan_effects(["film_grain", "vignette"], enabled=False)
    assert plan.enabled is False
    assert plan.directives == []


def test_effect_film_grain_filter():
    """film_grain emits noise=alls=<strength>:allf=t+u."""
    engine = EffectsEngine()
    d = EffectDirective(preset="film_grain", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d)
    assert flt == "noise=alls=13:allf=t+u"


def test_effect_vignette_filter():
    """vignette emits vignette=angle=...:eval=init."""
    engine = EffectsEngine()
    d = EffectDirective(preset="vignette", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d)
    assert flt.startswith("vignette=angle=")
    assert flt.endswith(":eval=init")


def test_effect_halation_glow_filter():
    """halation_glow emits isolated split/lutyuv/gblur/screen blend chain."""
    engine = EffectsEngine()
    d = EffectDirective(preset="halation_glow", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d, pad_prefix="hg")
    assert "split[hg_base][hg_src]" in flt
    assert "lutyuv=" in flt
    assert "gblur=sigma=" in flt
    assert "blend=all_mode=screen:all_opacity=" in flt


def test_effect_cinemascope_filter():
    """cinemascope emits 2.39:1 letterbox drawbox bars."""
    engine = EffectsEngine()
    d = EffectDirective(preset="cinemascope", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d)
    assert flt.count("drawbox=") == 2
    assert "2.39" in flt
    assert "color=black:t=fill" in flt


def test_effect_chromatic_aberration_filter():
    """chromatic_aberration converts to gbrp for rgbashift and back to yuv420p."""
    engine = EffectsEngine()
    d = EffectDirective(preset="chromatic_aberration", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d)
    assert flt.startswith("format=gbrp,rgbashift=")
    assert flt.endswith(",format=yuv420p")


def test_effect_ken_burns_filter():
    """ken_burns emits per-segment scale + animated crop expression."""
    engine = EffectsEngine()
    d = EffectDirective(preset="ken_burns", scope="per_segment", intensity=0.5)
    flt = engine.build_effect_filter(d, duration_sec=4.0)
    assert "scale=iw*1.175:-1" in flt
    assert "crop=iw/1.175:ih/1.175" in flt
    assert "/4.000" in flt


def test_effect_handheld_micro_filter():
    """handheld_micro emits 4% overscan sinusoidal crop + scale."""
    engine = EffectsEngine()
    d = EffectDirective(preset="handheld_micro", scope="per_segment", intensity=0.5)
    flt = engine.build_effect_filter(d, width=1920, height=1080)
    assert "crop=iw*0.96:ih*0.96" in flt
    assert "scale=1920:1080" in flt


def test_effect_beat_flash_filter_and_empty_noop():
    """beat_flash emits eq=brightness with between(t,...) and degrades to 'null' when empty."""
    engine = EffectsEngine()
    d = EffectDirective(preset="beat_flash", scope="global", intensity=0.5)
    flt = engine.build_effect_filter(d, beat_times=[1.0, 2.5, 4.0])
    assert flt.startswith("eq=brightness='")
    assert "between(t,1.000,1.150)" in flt
    assert "between(t,2.500,2.650)" in flt

    noop = engine.build_effect_filter(d, beat_times=[])
    assert noop == "null"


def test_effects_ordering_per_segment_vs_global():
    """plan_effects separates per_segment geometry effects from global post-color effects."""
    engine = EffectsEngine()
    plan = engine.plan_effects(
        ["cinemascope", "film_grain", "ken_burns", "vignette"],
        enabled=True,
    )
    assert plan.enabled is True
    assert [d.preset for d in plan.directives] == [
        "ken_burns",
        "film_grain",
        "vignette",
        "cinemascope",
    ]
    assert plan.directives[0].scope == "per_segment"
    assert all(d.scope == "global" for d in plan.directives[1:])


def test_effects_plan_frozen_and_opt_in_validator():
    """EffectsPlan enforces frozen=True, extra='forbid', and enabled=False gate."""
    with pytest.raises(ValidationError):
        EffectsPlan(
            enabled=False,
            directives=[EffectDirective(preset="film_grain")],
        )
    plan = EffectsPlan(enabled=False)
    with pytest.raises(ValidationError):
        plan.enabled = True  # type: ignore[misc]
