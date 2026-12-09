#version 140
// AIWS Retro CRT: the whole screen through one phosphor tube. GPL-2.0-or-later.
#include "colormanagement.glsl"

uniform sampler2D sampler;
in vec2 texcoord0;
out vec4 fragColor;

uniform vec3 tint;          // the phosphor, sRGB 0..1
uniform float mono;         // 1 = phosphor only: everything in the one colour (pictures, video, icons)
uniform float fade;         // 1 = paper: colour like an e-paper / NXTPAPER screen (matte, soft, warm)
uniform float scanlines;    // how dark the gaps between scan lines are, 0..1
uniform float glow;         // bloom around bright text and lines, 0..1
uniform float vignette;     // darker toward the edges of the tube, 0..1
uniform float lift;         // the tube's own faint glow: black is a dark phosphor (linear)
uniform float scanPeriod;   // device pixels per scan line
uniform vec2 texSize;       // the screen, device pixels
uniform vec4 monoRects[32]; // the bar, browsers, always-phosphor apps, other apps (device px, top-left: x0 y0 x1 y1)
uniform int monoCount;
uniform int barCount;       // the first barCount rects are the bar
uniform int webCount;       // the next webCount rects are browsers (web pages: any coloured element is content)
uniform int pureCount;      // the next pureCount rects are always-phosphor apps (no pictures at all)
uniform sampler2D maskTex;  // r: where the pictures are, g: how light the background is (1/8 size)
uniform int pictures;       // 1: the mask is there
uniform float targetHeight; // the render target, device pixels (gl_FragCoord counts from its bottom)
uniform int debugMask;      // 1: show the picture mask (red: picture, blue: page) - for tuning
uniform sampler2D winLight; // how light each window is on the whole (one texel per rect, winlight.frag)
uniform int haveWinLight;   // 1: winLight is there

int hit = -1;               // the rect this pixel is in (region())

// 0: elsewhere, 1: the bar, 2: an app's window, 3: a browser's window, 4: an always-phosphor app
int region()
{
    vec2 p = vec2(gl_FragCoord.x, targetHeight - gl_FragCoord.y);
    for (int i = 0; i < 32; ++i) {
        if (i >= monoCount) break;
        vec4 r = monoRects[i];
        if (p.x >= r.x && p.x < r.z && p.y >= r.y && p.y < r.w) {
            hit = i;
            return i < barCount ? 1 : i < barCount + webCount ? 3 : i < barCount + webCount + pureCount ? 4 : 2;
        }
    }
    return 0;
}

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec3 phosphor(float l, vec3 tl, float lt)
{
    float k = l / lt;               // (pictures: brighter than the phosphor overdrives toward white)
    vec3 p = tl * k;
    float over = max(k * max(tl.r, max(tl.g, tl.b)) - 1.0, 0.0);
    return min(p, vec3(1.0)) + min(over, 1.0) * 0.35 * (vec3(1.0) - tl);
}
vec3 tap(vec2 o) { return texture(sampler, texcoord0 + o / texSize).rgb; }

// Oklab (Bjorn Ottosson, 2020): lightness, and colour as a/b, perceptually even - so how
// colourful something is, and its hue, are judged and changed the way the eye sees them
vec3 toOklab(vec3 c)
{
    vec3 lms = vec3(dot(c, vec3(0.4122214708, 0.5363325363, 0.0514459929)),
                    dot(c, vec3(0.2119034982, 0.6806995451, 0.1073969566)),
                    dot(c, vec3(0.0883024619, 0.2817188376, 0.6299787005)));
    lms = pow(max(lms, vec3(0.0)), vec3(1.0 / 3.0));
    return vec3(dot(lms, vec3(0.2104542553, 0.7936177850, -0.0040720468)),
                dot(lms, vec3(1.9779984951, -2.4285922050, 0.4505937099)),
                dot(lms, vec3(0.0259040371, 0.7827717662, -0.8086757660)));
}

vec3 fromOklab(vec3 lab)
{
    vec3 lms = vec3(lab.x + 0.3963377774 * lab.y + 0.2158037573 * lab.z,
                    lab.x - 0.1055613458 * lab.y - 0.0638541728 * lab.z,
                    lab.x - 0.0894841775 * lab.y - 1.2914855480 * lab.z);
    lms = lms * lms * lms;
    return vec3(dot(lms, vec3(4.0767416621, -3.3077115913, 0.2309699292)),
                dot(lms, vec3(-1.2684380046, 2.6097574011, -0.3413193965)),
                dot(lms, vec3(-0.0041960863, -0.7034186147, 1.7076147010)));
}

// how much of a colour this is (0..1): perceptual chroma (a pastel is a colour; a grey, a
// near-black, a faintly tinted dark theme are not), and not the phosphor's own hue (text
// already in the phosphor is the phosphor)
float colourWeight(vec3 lab, vec3 tlab)
{
    float w = smoothstep(0.025, 0.06, length(lab.yz));
    if (length(tlab.yz) > 0.05) {
        float d = abs(atan(lab.z, lab.y) - atan(tlab.z, tlab.y));
        w *= smoothstep(0.2618, 0.6109, min(d, 6.2831853 - d));      // 15..35 degrees
    }
    return w;
}

// the colours on screen - one model for every pixel, after colour e-paper and TCL's
// NXTPAPER (docs/RETRO.md): greys go neutralPull of the way to the phosphor (an interface or
// a background all of it, inside a picture a tint; near-blacks always all of it, so a dark
// background is the same see-through phosphor whatever is around it); a colour keeps its
// hue exactly with paper chroma (about half at the default: soft, never vivid); lightness
// as on a reflective screen (soft ink blacks, a paper white below full); less deep blue, no
// yellow cast. mono 1: everything the phosphor; fade 0 and mono 0: the colours as they are
vec3 paperModel(vec3 c, float neutralPull, vec3 tl, float lt)
{
    float l = clamp(luma(c), 0.0, 1.0);
    vec3 lab = toOklab(max(c, vec3(0.0)));
    vec3 tlab = toOklab(tl);
    float w = colourWeight(lab, tlab);
    vec3 ph = toOklab(phosphor(l, tl, lt));
    float np = max(neutralPull, 1.0 - smoothstep(0.03, 0.08, l));
    np = min(np, clamp(mono / 0.3, 0.0, 1.0));
    vec3 grey = mix(lab, ph, np);
    float paperC = min(1.0, 2.0 * fade);
    vec3 col = vec3(lab.x, lab.yz * (1.0 - 0.5 * paperC));
    col = mix(col, ph, mono * mono * mono);
    vec3 o = mix(grey, col, w);
    o.yz *= 1.0 - 0.25 * fade * (1.0 - w);
    float pL = mix(fade, paperC, w);
    o.x = mix(o.x, 0.22 + 0.73 * o.x, pL);
    if (o.z < 0.0) {
        o.z *= 1.0 - 0.15 * pL;
    }
    return max(fromOklab(o), vec3(0.0));
}

// the picture mask, smoothed: a tent over 3 x 3 of its blocks, so where it is unsure the
// look changes as a soft gradient, never along a block's edge
vec4 maskAt(vec2 uv)
{
    vec2 px = 1.0 / vec2(textureSize(maskTex, 0));
    vec4 s = texture(maskTex, uv) * 4.0;
    s += (texture(maskTex, uv + vec2(px.x, 0.0)) + texture(maskTex, uv - vec2(px.x, 0.0))
          + texture(maskTex, uv + vec2(0.0, px.y)) + texture(maskTex, uv - vec2(0.0, px.y))) * 2.0;
    s += texture(maskTex, uv + px) + texture(maskTex, uv - px)
         + texture(maskTex, uv + vec2(px.x, -px.y)) + texture(maskTex, uv + vec2(-px.x, px.y));
    return s / 16.0;
}

// the page two pixels away along dir: flat, dark and colourless
bool pageNear(vec2 dir)
{
    vec3 a = tap(dir * 2.0);
    vec3 b = tap(dir * 3.0);
    float ca = length(vec2(a.r - a.g, 0.5 * (a.r + a.g) - a.b));
    return luma(a) < 0.3 && ca < 0.03 && max(abs(a.r - b.r), max(abs(a.g - b.g), abs(a.b - b.b))) < 0.004;
}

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

    // the phosphor: brightness becomes phosphor; the phosphor colour itself stays exactly
    // itself, brighter than it (white text, a sunny photo) overdrives toward white
    float lt = max(luma(tl), 0.05);

    // an interface is one phosphor: its white text the same green as its grey text
    float li = min(l, lt);
    if (where == 1) {
        c = phosphor(li, tl, lt);                     // the bar: always the phosphor
    } else if (where >= 2) {
        // an app: its interface in the phosphor, its content (pictures, video, artwork; on a
        // web page every coloured element) in the colour mode
        vec4 mk = pictures == 1 ? maskAt(texcoord0) : vec4(0.0);
        vec3 o = texture(sampler, texcoord0).rgb;
        float chroma = length(vec2(o.r - o.g, 0.5 * (o.r + o.g) - o.b));
        float picture = where == 4 ? 0.0 : mk.r;      // always-phosphor apps: no pictures at all
        if (picture > 0.0 && chroma < 0.06) {
            // text beside or over pictures: a colourless pixel with a flat, dark, colourless
            // background two pixels away on BOTH sides (left and right, or above and below)
            // is a stroke of the page's text, not the picture; a picture's own edge has the
            // page on one side only and stays picture
            for (int axis = 0; axis < 2; ++axis) {
                vec2 dir = axis == 0 ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
                if (pageNear(dir) && pageNear(-dir)) {
                    picture = 0.0;
                    break;
                }
            }
        }
        if (picture > 0.0 && chroma < 0.03 && luma(o) < 0.3) {
            // between and around pictures a dark interface shows through: a flat, dark,
            // colourless pixel stays phosphor (a photo's bright flat parts - white clouds,
            // a blown-out sky - stay picture)
            vec3 d = max(max(abs(tap(vec2(2.0, 0.0)) - o), abs(tap(vec2(-2.0, 0.0)) - o)),
                         max(abs(tap(vec2(0.0, 2.0)) - o), abs(tap(vec2(0.0, -2.0)) - o)));
            if (max(d.r, max(d.g, d.b)) < 0.004) {
                picture = 0.0;
            }
        }
        if (where != 4) {
            // every colour in every app and page is content in the paper colour, whatever
            // the mask found - so no coloured picture ever ends in block-shaped edges
            picture = max(picture, colourWeight(toOklab(max(c, vec3(0.0))), toOklab(tl)));
        }
        // e-paper: a light background (a white page, a light app) turns into the dark screen,
        // its dark text into phosphor - like the file manager and everything else
        // (not in browsers: Dark Reader darkens the page itself; never inside a picture)
        // only in an app that is light on the whole (a white document, a light theme): a
        // white card in a dark app (Discord's QR code) stays light, so a phone can scan it
        float wl = haveWinLight == 1 && hit >= 0 ? texelFetch(winLight, ivec2(hit, 0), 0).r : 1.0;
        float light = where == 2 ? smoothstep(0.55, 0.75, mk.g) * smoothstep(0.45, 0.6, wl) * (1.0 - picture) : 0.0;
        float lu = mix(li, min(pow(1.0 - pow(l, 1.0 / 2.2), 2.2), lt), light);
        // the interface in the phosphor, its pictures as they are - then both through the
        // same colour mode, as the Control Center itself is drawn: every app's background is
        // the Control Center's (its tint and, with see-through windows, the frosted desktop
        // behind), whatever grey the app paints, and a picture's greys look the same whether
        // the mask found them or not
        c = paperModel(mix(phosphor(lu, tl, lt), c, picture), mix(1.0, mono, picture), tl, lt);
        if (debugMask == 1) {
            c = mix(c, vec3(mk.r, 0.0, mk.b), 0.6);
        } else if (debugMask == 2) {
            c = vec3(picture, clamp(l * 10.0, 0.0, 1.0), light);    // after the per-pixel rules
        } else if (debugMask == 3) {
            c = vec3(mk.g);       // the mask's lightness, as the mask sees the screen
        } else if (debugMask == 4) {
            c = vec3(wl, light, 0.0);   // how light the window is on the whole; e-paper
        }
    } else {
        c = paperModel(c, mono, tl, lt);              // AIWS's windows, terminals, games, fullscreen
    }
    c += tl * lift * (1.0 - l);
    float sl = 0.5 + 0.5 * cos(6.2831853 * gl_FragCoord.y / max(1.0, scanPeriod));
    c *= 1.0 - scanlines * sl;
    vec2 d = (texcoord0 - 0.5) * vec2(1.0, texSize.y / max(texSize.x, 1.0));
    c *= 1.0 - vignette * smoothstep(0.28, 0.85, length(d));
    tex.rgb = c * white;
    fragColor = nitsToDestinationEncoding(tex);
}
