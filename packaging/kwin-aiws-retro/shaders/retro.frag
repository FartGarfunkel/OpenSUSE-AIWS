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

// 0: elsewhere, 1: the bar, 2: an app's window, 3: a browser's window, 4: an always-phosphor app
int region()
{
    vec2 p = vec2(gl_FragCoord.x, targetHeight - gl_FragCoord.y);
    for (int i = 0; i < 32; ++i) {
        if (i >= monoCount) break;
        vec4 r = monoRects[i];
        if (p.x >= r.x && p.x < r.z && p.y >= r.y && p.y < r.w) {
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

// the colour mode (Colours on screen): mono takes the phosphor - greys and whites all the
// way, real colours (coloured text, a red error, a blue link, a photo's hues) only a little,
// so they stay what they are; at full strength everything is the phosphor. fade is paper,
// like an e-paper or NXTPAPER screen: matte, colours softened, warm paper whites, soft ink
// blacks, a little less blue
vec3 colourMode(vec3 c, float l, vec3 tl, float lt)
{
    vec3 mode = c;
    if (mono > 0.0) {
        vec3 gc = pow(max(c, vec3(0.0)), vec3(1.0 / 2.2));
        float hi = max(gc.r, max(gc.g, gc.b));
        float sat = hi > 0.02 ? (hi - min(gc.r, min(gc.g, gc.b))) / hi : 0.0;
        float pull = mono * (1.0 - 0.85 * smoothstep(0.12, 0.5, sat) * (1.0 - mono));
        mode = mix(mode, phosphor(l, tl, lt), pull);
    }
    if (fade > 0.0) {
        vec3 g = pow(max(mode, vec3(0.0)), vec3(1.0 / 2.2));
        float y = dot(g, vec3(0.299, 0.587, 0.114));
        vec3 f = mix(vec3(y), g, 0.62);                                       // matte: softer colour
        f = mix(vec3(0.105, 0.098, 0.090), vec3(0.935, 0.915, 0.860), f);     // ink to paper
        f *= vec3(1.0, 0.985, 0.94);                                           // less blue
        mode = mix(mode, pow(max(f, vec3(0.0)), vec3(2.2)), fade);
    }
    return mode;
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

    vec3 mode = colourMode(c, l, tl, lt);

    // an interface is one phosphor: its white text the same green as its grey text
    float li = min(l, lt);
    if (where == 1) {
        c = phosphor(li, tl, lt);                     // the bar: always the phosphor
    } else if (where >= 2) {
        // an app: its interface in the phosphor, its content (pictures, video, artwork; on a
        // web page every coloured element) in the colour mode
        vec4 mk = pictures == 1 ? texture(maskTex, texcoord0) : vec4(0.0);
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
        if (where == 3) {
            picture = max(picture, smoothstep(0.06, 0.14, chroma));   // logos, badges, images
        }
        // e-paper: a light background (a white page, a light app) turns into the dark screen,
        // its dark text into phosphor - like the file manager and everything else
        // (not in browsers: Dark Reader darkens the page itself; never inside a picture)
        float light = where == 2 ? smoothstep(0.55, 0.75, mk.g) * (1.0 - picture) : 0.0;
        float lu = mix(li, min(pow(1.0 - pow(l, 1.0 / 2.2), 2.2), lt), light);
        // glass: a window's dark background is drawn as the Control Center's is - the
        // phosphor's own dark tint at that brightness, through the colour mode - so every
        // app has its smoky tint and, with see-through windows, the same frosted desktop
        // behind it, whatever grey the app paints; its text and lines are phosphor
        float keep = (1.0 - smoothstep(0.04, 0.07, l)) * (1.0 - light);
        vec3 ui = mix(phosphor(lu, tl, lt), colourMode(phosphor(l, tl, lt), l, tl, lt), keep);
        c = mix(ui, mode, picture);
        if (debugMask == 1) {
            c = mix(c, vec3(mk.r, 0.0, mk.b), 0.6);
        } else if (debugMask == 2) {
            c = vec3(keep, clamp(l * 10.0, 0.0, 1.0), light);
        } else if (debugMask == 3) {
            c = vec3(mk.g);       // the mask's lightness, as the mask sees the screen
        }
    } else {
        c = mode;
    }
    c += tl * lift * (1.0 - l);
    float sl = 0.5 + 0.5 * cos(6.2831853 * gl_FragCoord.y / max(1.0, scanPeriod));
    c *= 1.0 - scanlines * sl;
    vec2 d = (texcoord0 - 0.5) * vec2(1.0, texSize.y / max(texSize.x, 1.0));
    c *= 1.0 - vignette * smoothstep(0.28, 0.85, length(d));
    tex.rgb = c * white;
    fragColor = nitsToDestinationEncoding(tex);
}
