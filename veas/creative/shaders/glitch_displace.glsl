// License: MIT
// Author: Matt DesLauriers (https://github.com/gl-transitions/gl-transitions)
// Adapted for VEAS Tier B ModernGL transition runner.

float random(vec2 co) {
    float a = 12.9898;
    float b = 78.233;
    float c = 43758.5453;
    float dt = dot(co.xy, vec2(a, b));
    float sn = mod(dt, 3.14);
    return fract(sin(sn) * c);
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float a = random(i);
    float b = random(i + vec2(1.0, 0.0));
    float c = random(i + vec2(0.0, 1.0));
    float d = random(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(a, b, u.x) + (c - a) * u.y * (1.0 - u.x) + (d - b) * u.x * u.y;
}

vec4 transition(vec2 p) {
    float n = noise(p * 12.0 + progress * 4.0);
    float disp = (1.0 - abs(progress * 2.0 - 1.0)) * 0.08 * (n - 0.5);
    vec2 uvFrom = clamp(p + vec2(disp, 0.0), 0.0, 1.0);
    vec2 uvTo = clamp(p - vec2(disp, 0.0), 0.0, 1.0);
    return mix(getFromColor(uvFrom), getToColor(uvTo), smoothstep(0.2, 0.8, progress));
}
