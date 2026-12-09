#version 140
// AIWS Retro: the picture mask, cleaned up - min (shrink) or max (grow) along one axis.
// Shrink then grow drops small coloured things (icons, logos, buttons); grow then shrink
// fills the calm parts of a photo (a sky). GPL-2.0-or-later.
uniform sampler2D sampler;  // the mask
uniform vec2 maskSize;
uniform vec2 dir;           // (1, 0) or (0, 1)
uniform int radius;         // texels
uniform int grow;           // 1: max, 0: min
out vec4 fragColor;

void main()
{
    vec2 uv = gl_FragCoord.xy / maskSize;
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
