#version 140
// AIWS Retro CRT: the whole screen through one phosphor tube. GPL-2.0-or-later.
#include "colormanagement.glsl"

uniform sampler2D sampler;
in vec2 texcoord0;
out vec4 fragColor;

uniform vec3 tint;          // the phosphor, sRGB 0..1
uniform float mono;         // 1 = phosphor only: everything in the one colour (pictures, video, icons)
uniform float fade;         // 1 = muted 80s colour: faded dyes, milky blacks, cream highlights
uniform float scanlines;    // how dark the gaps between scan lines are, 0..1
uniform float glow;         // bloom around bright text and lines, 0..1
uniform float vignette;     // darker toward the edges of the tube, 0..1
uniform float lift;         // the tube's own faint glow: black is a dark phosphor (linear)
uniform float scanPeriod;   // device pixels per scan line
uniform vec2 texSize;       // the screen, device pixels
uniform vec4 monoRects[32]; // pure phosphor here: the bar, then the apps (device px, top-left origin: x0 y0 x1 y1)
uniform int monoCount;
uniform int barCount;       // the first barCount rects are the bar
uniform sampler2D maskTex;  // where the pictures are (1/8 size, same layout as the screen texture)
uniform int pictures;       // 1: the mask is there
uniform float targetHeight; // the render target, device pixels (gl_FragCoord counts from its bottom)

// 0: elsewhere, 1: the bar, 2: an app's window
int region()
{
    vec2 p = vec2(gl_FragCoord.x, targetHeight - gl_FragCoord.y);
    for (int i = 0; i < 32; ++i) {
        if (i >= monoCount) break;
        vec4 r = monoRects[i];
        if (p.x >= r.x && p.x < r.z && p.y >= r.y && p.y < r.w) return i < barCount ? 1 : 2;
    }
    return 0;
}

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec3 tap(vec2 o) { return texture(sampler, texcoord0 + o / texSize).rgb; }

void main()
{
    vec4 tex = texture(sampler, texcoord0);
    if (glow > 0.0) {
        // light spreads from bright strokes: three rings of neighbours
        vec3 b = (tap(vec2(1.0, 0.0)) + tap(vec2(-1.0, 0.0)) + tap(vec2(0.0, 1.0)) + tap(vec2(0.0, -1.0))) * 0.16
               + (tap(vec2(2.0, 0.0)) + tap(vec2(-2.0, 0.0)) + tap(vec2(0.0, 2.0)) + tap(vec2(0.0, -2.0))) * 0.09
               + (tap(vec2(3.0, 1.0)) + tap(vec2(-3.0, -1.0)) + tap(vec2(1.0, -3.0)) + tap(vec2(-1.0, 3.0))) * 0.05;
        tex.rgb += glow * b * 0.9;
    }
    tex = sourceEncodingToNitsInDestinationColorspace(tex);
    float white = max(1e-4, destinationReferenceLuminance);
    vec3 c = tex.rgb / white;
    vec3 tl = pow(tint, vec3(2.2));                 // the phosphor, linear like c
    float l = clamp(luma(c), 0.0, 1.0);
    int where = monoCount > 0 ? region() : 0;
    // in an app: its interface in the phosphor, its pictures (photos, video, artwork) in the
    // colour mode's colours; the bar always in the phosphor
    float picture = (where == 2 && pictures == 1) ? texture(maskTex, texcoord0).r : 0.0;
    if (picture > 0.0) {
        // between and around pictures the interface shows through: a flat, colourless pixel
        // stays phosphor (photos and video almost never have one)
        vec3 o = texture(sampler, texcoord0).rgb;
        if (length(vec2(o.r - o.g, 0.5 * (o.r + o.g) - o.b)) < 0.03) {
            vec3 d = max(max(abs(tap(vec2(2.0, 0.0)) - o), abs(tap(vec2(-2.0, 0.0)) - o)),
                         max(abs(tap(vec2(0.0, 2.0)) - o), abs(tap(vec2(0.0, -2.0)) - o)));
            if (max(d.r, max(d.g, d.b)) < 0.004) {
                picture = 0.0;
            }
        }
    }
    float m = where == 1 ? 1.0 : where == 2 ? mix(1.0, mono, picture) : mono;
    float fd = where == 1 ? 0.0 : where == 2 ? fade * picture : fade;
    if (m > 0.0) {
        // brightness becomes phosphor: the phosphor colour itself stays exactly itself,
        // brighter than it (white text, a sunny photo) overdrives toward white
        float k = l / max(luma(tl), 0.05);
        vec3 p = tl * k;
        float over = max(k * max(tl.r, max(tl.g, tl.b)) - 1.0, 0.0);
        p = min(p, vec3(1.0)) + min(over, 1.0) * 0.35 * (vec3(1.0) - tl);
        c = mix(c, p, m);
    }
    if (fd > 0.0) {
        // a faded Polaroid: dyes washed out, blacks lifted and milky, shadows a touch teal,
        // highlights cream (graded in display gamma)
        vec3 g = pow(max(c, vec3(0.0)), vec3(1.0 / 2.2));
        float y = dot(g, vec3(0.299, 0.587, 0.114));
        vec3 f = mix(vec3(y), g, 0.55);
        f = f * 0.86 + vec3(0.075, 0.068, 0.06);
        f *= mix(vec3(0.94, 1.0, 1.03), vec3(1.0, 0.97, 0.87), clamp(y, 0.0, 1.0));
        c = mix(c, pow(max(f, vec3(0.0)), vec3(2.2)), fd);
    }
    c += tl * lift * (1.0 - l);
    float sl = 0.5 + 0.5 * cos(6.2831853 * gl_FragCoord.y / max(1.0, scanPeriod));
    c *= 1.0 - scanlines * sl;
    vec2 d = (texcoord0 - 0.5) * vec2(1.0, texSize.y / max(texSize.x, 1.0));
    c *= 1.0 - vignette * smoothstep(0.28, 0.85, length(d));
    tex.rgb = c * white;
    fragColor = nitsToDestinationEncoding(tex);
}
