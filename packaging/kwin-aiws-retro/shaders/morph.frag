#version 140
// AIWS Retro: the picture mask, cleaned up - one pass along one axis.
//   0 shrink (min), 1 grow (max): shrink then grow drops small coloured things (icons,
//     logos, buttons)
//   2 fill: what has picture on both sides within radius is picture too
//   3 region: a picture fills its rectangle - along the axis, picture reaches every block
//     up to the page around it (b: the page; never through it), so the flat parts of a
//     video or photo (a white game window, a calm sky) show like the rest of it; a small
//     patch of page inside a picture (a dark spot) is filled when picture lies on both sides
// GPL-2.0-or-later.
uniform sampler2D sampler;  // the mask (r picture, g lightness, b page)
uniform vec2 maskSize;
uniform vec2 dir;           // (1, 0) or (0, 1)
uniform int radius;         // texels
uniform int grow;           // the mode, above
out vec4 fragColor;

const float WALL = 0.4;     // this much page in a block stops a picture

void main()
{
    vec2 uv = gl_FragCoord.xy / maskSize;
    vec4 me = texture(sampler, uv);
    if (grow == 3) {
        float best = me.r;
        if (me.b >= WALL) {
            float before = 0.0;
            float after = 0.0;
            for (int i = 1; i <= 2; ++i) {
                before = max(before, texture(sampler, uv - dir * float(i) / maskSize).r);
                after = max(after, texture(sampler, uv + dir * float(i) / maskSize).r);
            }
            best = max(best, min(before, after));
        } else {
            for (int side = 0; side < 2; ++side) {
                vec2 step_ = (side == 0 ? dir : -dir) / maskSize;
                for (int i = 1; i <= 96; ++i) {
                    if (i > radius || best >= 0.999) break;
                    vec4 t = texture(sampler, uv + step_ * float(i));
                    if (t.b >= WALL) break;
                    best = max(best, t.r);
                }
            }
        }
        fragColor = vec4(best, me.g, me.b, me.a);
        return;
    }
    if (grow == 2) {
        float before = 0.0;
        float after = 0.0;
        for (int i = 1; i <= 16; ++i) {
            if (i > radius) break;
            before = max(before, texture(sampler, uv - dir * float(i) / maskSize).r);
            after = max(after, texture(sampler, uv + dir * float(i) / maskSize).r);
        }
        fragColor = vec4(max(me.r, min(before, after)), me.g, me.b, me.a);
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
    fragColor = vec4(v, me.g, me.b, me.a);    // lightness, page and colourfulness pass through
}
