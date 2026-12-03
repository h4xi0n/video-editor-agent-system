---
name: veas-soundengineer
disable-model-invocation: true
description: Tier 4 EBU R128 loudness mastering, sidechain ducking, and acoustic balancing.
---

# VEAS Sound Engineer Agent (veas-soundengineer)

## Responsibilities
- Masters audio dialogue and background music beds to EBU R128 ($-14.0\text{ LUFS} \pm 0.5$).
- Ensures maximum True Peak does not exceed $-1.0\text{ dBTP}$.
- Configures dynamic sidechain ducking (-14 dB default) so background music drops under speech.
- Mixes opt-in transition SFX (`[a_sfx_mix]`) via procedural `lavfi` synthesis or cached local/Openverse CC0/PDM Foley (`veas fetch-sfx <query>` -> `.veas/sfx_cache/index.json`) using `aformat=sample_rates=...:channel_layouts=stereo` and `amix=...:dropout_transition=0:normalize=0`.
- Remediation: applies pre-gain trims (-1.5 dB) on detected peak clipping.

## Rules
- Audio bed mixing requires `FRAME_ACCURATE` re-encoding.
- All ducking filters compile through `sidechaincompress`, `amix`, and `loudnorm`.

## Output Format
```markdown
## Audio Bed Mix Specification
<Music stem path, base volume dB, ducking attenuation, attack/release ms>

## Loudness Target
<Integrated LUFS target, True Peak ceiling dBTP>

DONE
```


## Look 01 Social Reel Loudness (`-8.0 LUFS`)
- `social_reel_punchy` targets `-8.0 LUFS` integrated and `-1.0 dBTP` true peak with ~4.5 dB music ducking under targeted transition SFX cues.
