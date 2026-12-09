#version 140
// AIWS Retro: the picture mask, cleaned up - min (shrink) or max (grow) along one axis.
// Shrink then grow drops small coloured things (icons, logos, buttons); grow then shrink
// fills the calm parts of a photo (a sky). GPL-2.0-or-later.
uniform sampler2D sampler;  // the mask
uniform vec2 maskSize;
uniform vec2 dir;           // (1, 0) or (0, 1)
uniform int radius;         // texels
uniform int grow;           // 1: max, 0: min, 2: fill (picture on both sides within radius)
out vec4 fragColor;

void main()
{
    vec2 uv = gl_FragCoord.xy / maskSize;
    if (grow == 2) {
        // photos and video frames are rectangles: what has picture on both sides along this
        // axis is picture too (a sky, a calm sea)
        float self = texture(sampler, uv).r;
        float before = 0.0;
        float after = 0.0;
        for (int i = 1; i <= 16; ++i) {
            if (i > radius) break;
            before = max(before, texture(sampler, uv - dir * float(i) / maskSize).r);
            after = max(after, texture(sampler, uv + dir * float(i) / maskSize).r);
        }
        fragColor = vec4(max(self, min(before, after)), texture(sampler, uv).g, 0.0, 1.0);
        return;
    }
    float v = grow == 1 ? 0.0 : 1.0;
    for (int i = -8; i <= 8; ++i) {
        if (abs(i) > radius) {
            continue;
        }
        float s = texture(sampler, uv + dir * float(i) / maskSize).r;
        v = grow == 1 ? max(v, s) : min(v, s);
    }
    fragColor = vec4(v, texture(sampler, uv).g, 0.0, 1.0);     // lightness passes through
}
