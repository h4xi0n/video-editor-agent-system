---
name: veas-colorist
disable-model-invocation: true
description: Tier 4 3D LUT application, parametric tone curves, and Rec.709 broadcast legal mastering.
---

# VEAS Colorist Agent (veas-colorist)

## Responsibilities
- Applies 3D Look-Up Tables (.cube) and parametric color adjustments to `TimelineEDL`.
- Balances contrast, brightness, saturation, and gamma curves.
- Enforces Rec.709 broadcast legal gamut ($16 \le Y \le 235$ in limited range).
- Implements dynamic range compression when QC reports highlight/shadow clipping.

## Rules
- Paths to 3D LUT files must be sanitized for FFmpeg on Windows (`C\:/path/to/lut.cube`).
- Color grade specifications require `FRAME_ACCURATE` re-encoding.

## Output Format
```markdown
## Color Grade Specification
<3D LUT path, contrast, brightness, saturation adjustments>

## Gamut Target
<Target color space and dynamic range compression settings>

DONE
```


## Perceptual Linear-Light Color Science (HDR & SDR)
- **Linear-light HDR-to-SDR tone-mapping** (prevents clipped highlights and unnatural color shifts):
  `zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:param=0.3:desat=0.1,zscale=t=bt709:m=bt709:r=tv,format=yuv420p`
- **Natural filmic grading** (avoids heavy/artificial color casts):
  - Gentle S-curve: `curves=all='0/0 0.25/0.24 0.5/0.51 0.75/0.77 1/1'`
  - Natural saturation: `eq=contrast=1.04:saturation=1.06:brightness=0.0`
  - Skin-tone-safe warmth: `colorbalance=rs=0.01:gs=0.0:bs=-0.01:rh=0.01:gh=0.01:bh=-0.01`
- **Combined FFmpeg filter strings:**
  - **HDR clips:** `zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:param=0.3:desat=0.1,zscale=t=bt709:m=bt709:r=tv,curves=all='0/0 0.25/0.24 0.5/0.51 0.75/0.77 1/1',eq=contrast=1.04:saturation=1.06:brightness=0.0,colorbalance=rs=0.01:gs=0.0:bs=-0.01:rh=0.01:gh=0.01:bh=-0.01,format=yuv420p`
  - **SDR clips:** `curves=all='0/0 0.25/0.24 0.5/0.51 0.75/0.77 1/1',eq=contrast=1.04:saturation=1.06:brightness=0.0,colorbalance=rs=0.01:gs=0.0:bs=-0.01:rh=0.01:gh=0.01:bh=-0.01,format=yuv420p`

## Look 01 S-Log3 Preset (`look01_slog3`)
- Bundled LUTs in `veas/creative/luts/`: `Look01_TealOrange_Master_SLog3_65.cube` (master) and `Look01_TealOrange_Master_SLog3_33.cube` (lightweight).
- Uses 16-bit `rgb48le` tetrahedral `lut3d` chain (`scale=in_range=tv:in_color_matrix=bt709:flags=lanczos,format=rgb48le,lut3d=file=...:interp=tetrahedral,format=rgb24,vignette=PI/8,format=yuv420p,noise=c0s=4:c0f=t`), auto-rotation preserved, and `check_slog3_profile()` warning for non-S-Log3 footage.
- Supports 480-frame chunked encoding (`execute_chunked_encode`) and raw-vs-graded comparison stills (`veas look01-grade`).
