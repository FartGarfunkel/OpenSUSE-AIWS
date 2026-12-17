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
uniform vec4 monoRects[64]; // one per window, the topmost first (device px, top-left origin: x0 y0 x1 y1)
uniform int rectKind[64];   // what that window is: region() below
uniform int monoCount;
uniform sampler2D maskTex;  // r: where the pictures are (debug view), g: how light (1/8 size; winlight)
uniform int pictures;       // 1: the mask is there
uniform float targetHeight; // the render target, device pixels (gl_FragCoord counts from its bottom)
uniform int debugMask;      // 1: show the picture mask (red: picture, blue: page) - for tuning
uniform float brightness;   // the picture controls (Control Center, aiws retro brightness|contrast|gamma):
uniform float contrast;     //   brightness x, contrast 0 (soft paper blacks) .. 1 (deep blacks), gamma
uniform float gammaPower;   //   (above 1 darker midtones, below 1 lighter)
uniform float paperWarmth;  // the paper (Control Center > Paper): front-light warmth -1 cool .. 1 warm
uniform float paperWhite;   //   the paper white, Oklab lightness
uniform float paperChroma;  //   the strongest colour the page holds, Oklab chroma
uniform float paperGrain;   //   the matte grain, 0..1
uniform int paperLevels;    //   the ink's levels per channel: 0 smooth, 16 E Ink's 4096 colours (dithered)
uniform sampler2D winLight; // how light each window is on the whole (one texel per rect, winlight.frag)
uniform int haveWinLight;   // 1: winLight is there

int hit = -1;               // the rect this pixel is in (region())

const float SEE_THROUGH = 0.0035;   // the background of AIWS's own windows over the frosted desktop (linear)

// 0: elsewhere (AIWS's windows, terminals, fullscreen, the desktop), 1: the bar, 2: an app,
// 3: a browser, 4: an always-phosphor app, 5: a picture window (a game, a player or viewer
// that says it shows a video or photo), 6: a picture viewer or editor (an app, but never
// measured as a whole). The first rect a pixel is in is the window seen there.
int region()
{
    vec2 p = vec2(gl_FragCoord.x, targetHeight - gl_FragCoord.y);
    for (int i = 0; i < 64; ++i) {
        if (i >= monoCount) break;
        vec4 r = monoRects[i];
        if (p.x >= r.x && p.x < r.z && p.y >= r.y && p.y < r.w) {
            hit = i;
            return rectKind[i];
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

// how much of its own colour a pixel keeps (0..1) - the same curve for every pixel, the
// way a phosphor tube treats everything alike: no picture finder, no switch between "a
// grey" and "a colour". A grey or a white is the phosphor (0); a colour keeps as much of
// itself as it has, in proportion to its perceptual chroma (Oklab), all of it from 0.12 (a
// strong red, a blue sky). In proportion, so compression noise, a face's shadow side or a
// beige ceiling change it as little as they change the picture: nothing can break into
// patches. Every hue alike: colours near the phosphor's own hue used to count as phosphor,
// which with an amber phosphor turned skin, wood and every warm colour into flat amber
// (text drawn in the phosphor comes out the same either way)
float colourWeight(vec3 lab)
{
    return clamp(length(lab.yz) / 0.12, 0.0, 1.0);
}

// the colours on screen - one model for every pixel, after colour e-paper and TCL's
// NXTPAPER (docs/RETRO.md): greys go neutralPull of the way to the phosphor (an interface or
// a background all of it, inside a picture a tint; near-blacks always all of it, so a dark
// background is the same see-through phosphor whatever is around it); a colour keeps its
// hue exactly with paper chroma (about half at the default: soft, never vivid); lightness
// as on a reflective screen (soft ink blacks, a paper white below full); less deep blue, no
// yellow cast. mono 1: everything the phosphor; fade 0 and mono 0: the colours as they are
// The page (Oklab), after colour e-paper (E Ink Kaleido 3: a colour filter over black-and-white
// ink, "tender" colour, a darker page than mono e-ink, a blue-reducing front light) and TCL
// NXTPAPER's Colour Paper mode ("warm tones", a matte etched surface): a warm light-grey paper
// white, never a lit white; a soft warm ink black. Everything here is a Control Center
// control (Paper): warmth, paper white, colour strength, grain, ink levels. docs/RETRO.md.
const float PAPER_INK = 0.285;     // the ink's lightness at Contrast 0 (~ #33302C)

// the front light's colour as an Oklab tint of the page: warm toward a soft amber (an
// e-reader's warm light, NXTPAPER's Colour Paper), cool toward a faint blue-white
vec2 paperTint()
{
    return paperWarmth >= 0.0 ? vec2(0.0045, 0.019) * paperWarmth : vec2(0.0015, 0.013) * paperWarmth;
}

// E Ink's ink: a few levels per channel, ordered dither (fixed to the screen's pixels)
float bayer4(ivec2 p)
{
    const float m[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0,
                                  3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);
    return (m[(p.x & 3) + 4 * (p.y & 3)] + 0.5) / 16.0;
}

vec3 inkLevels(vec3 c)
{
    float n = float(paperLevels - 1);
    vec3 g = pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2));
    g = floor(g * n + bayer4(ivec2(gl_FragCoord.xy))) / n;
    return pow(clamp(g, 0.0, 1.0), vec3(2.2));
}

// the matte surface: fixed to the screen's pixels (never moving, never shimmering), a fine
// tooth with a coarser fibre under it, -0.5..0.5
float matteGrain()
{
    vec2 p = floor(gl_FragCoord.xy);
    float fine = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
    float fibre = fract(sin(dot(floor(p / 3.0), vec2(39.3468, 11.135))) * 24634.6345);
    return (fine - 0.5) * 0.6 + (fibre - 0.5) * 0.4;
}

vec3 paperModel(vec3 c, float w, float neutralPull, vec3 tl, float lt)
{
    float l = clamp(luma(c), 0.0, 1.0);
    vec3 lab = toOklab(max(c, vec3(0.0)));
    vec3 ph = toOklab(phosphor(l, tl, lt));
    float np = max(neutralPull, 1.0 - smoothstep(0.03, 0.08, l));
    np = min(np, clamp(mono / 0.3, 0.0, 1.0));
    vec3 grey = mix(lab, ph, np);
    float paper = min(1.0, 2.0 * fade);
    // tender colour: chroma soft-clipped, not halved - a faint colour keeps nearly all of itself,
    // a vivid one tops out at PAPER_CMAX (Kaleido's watercolour); the hue never moves
    float C = length(lab.yz);
    float cmax = max(paperChroma, 1e-4);
    float Cp = cmax * tanh(C / cmax);
    vec2 ab = C > 1e-5 ? lab.yz * (mix(C, Cp, paper) / C) : lab.yz;
    vec3 col = mix(vec3(lab.x, ab), ph, mono * mono * mono);
    vec3 o = mix(grey, col, w);
    o.yz *= mix(1.0 - 0.45 * paper, 1.0, w);
    // lightness as on the page: soft ink to a warm paper white (Contrast deepens both toward the
    // screen's own); a colour sits darker than the page in proportion to its colour (the filter
    // over the ink takes light: blues most)
    float ink = PAPER_INK * (1.0 - contrast);
    float white = paperWhite + (1.0 - paperWhite) * 0.5 * contrast;
    float t = clamp(o.x, 0.0, 1.0);
    o.x = mix(o.x, ink + (white - ink) * t, paper);
    float cn = length(o.yz);
    o.x -= paper * (0.85 * cn + (o.z < 0.0 ? 0.6 * -o.z : 0.0));
    if (o.z < 0.0) {
        o.z *= 1.0 - 0.25 * paper;          // less deep blue (a blue-reducing front light)
    }
    // the page's own warm tone shows through everything but the phosphor's colours
    o.yz += paper * (1.0 - mono) * paperTint() * (0.35 + 0.65 * t);
    // the matte grain, stronger on the light page than in the ink
    o.x += paper * 0.03 * paperGrain * matteGrain() * (0.35 + 0.65 * t);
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

void main()
{
    vec4 tex = texture(sampler, texcoord0);
    if (debugMask == 7) {
        fragColor = tex;        // what the tube is given, untouched (preview/ research captures)
        return;
    }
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
        // the bar: always the phosphor (every tray icon matches), paper-soft like the rest
        c = paperModel(phosphor(li, tl, lt), 0.0, 1.0, tl, lt);
    } else {
        // Every pixel through the same tube (colourWeight): whites and greys the phosphor,
        // colours as much of their own as they have. The window as a whole (winlight.frag):
        // r how light it is, g its background - never for a picture viewer (6): its window is
        // mostly the picture, and a bright photo turned the whole viewer dark (e-paper) and
        // each photo moved its background tone
        vec2 win = haveWinLight == 1 && hit >= 0 && where >= 2 && where != 6
                   ? texelFetch(winLight, ivec2(hit, 0), 0).rg : vec2(0.0, -1.0);
        if (win.y >= 0.0 && win.y < 0.35) {
            // a dark app: its background shifted to the see-through tone of the Control Center
            // and the terminals, whatever grey the app paints (text and pictures shift with it)
            float d = max(pow(win.y, 2.2) - SEE_THROUGH, 0.0);
            c = max(c - vec3(d), vec3(0.0)) / (1.0 - d);
            l = clamp(luma(c), 0.0, 1.0);
            li = min(l, lt);
        }
        float w = where == 4 ? 0.0 : colourWeight(toOklab(max(c, vec3(0.0))));
        // e-paper: an app that is light on the whole (a white document, a light theme) turns
        // into the dark screen, its dark text phosphor; a white card in a dark app stays light
        // (Discord's QR code stays scannable); never in browsers (Dark Reader darkens pages)
        float light = where == 2 && win.y >= 0.0 ? smoothstep(0.5, 0.65, win.x) : 0.0;
        float lu = mix(li, min(pow(1.0 - pow(l, 1.0 / 2.2), 2.2), lt), light);
        if (where == 5) {
            // games, and players and viewers that say they show a photo or a video: the whole
            // window is a picture - its whites and greys paper-soft, a tint of the phosphor
            c = paperModel(c, w, mono, tl, lt);
        } else {
            c = paperModel(mix(phosphor(lu, tl, lt), c, w), w, 1.0, tl, lt);
        }
        if (debugMask == 1) {
            vec4 mk = pictures == 1 ? maskAt(texcoord0) : vec4(0.0);
            c = mix(c, vec3(mk.r, 0.0, mk.b), 0.6);
        } else if (debugMask == 2) {
            c = vec3(w, clamp(l * 10.0, 0.0, 1.0), light);      // colour, lightness, e-paper
        } else if (debugMask == 4) {
            c = vec3(win.x, clamp(win.y * 2.0, 0.0, 1.0), light);  // the window: light, background
        }
    }
    if (debugMask == 6) {
        // which window rect (for tuning): red = (index + 1) / 64 exactly, green = how light the
        // window measured, blue = its background (winlight r, g), no tube on top
        vec2 wl = haveWinLight == 1 && hit >= 0 ? texelFetch(winLight, ivec2(hit, 0), 0).rg : vec2(0.0);
        fragColor = vec4(float(hit + 1) / 64.0, wl.r, wl.g, 1.0);
        return;
    }
    if (debugMask == 5) {
        // which kind of window each pixel is: grey elsewhere, green bar, blue app, cyan browser,
        // red always-phosphor app, yellow picture window, magenta picture viewer; brightness:
        // how much paper (fade)
        vec3 k = where == 6 ? vec3(1.0, 0.0, 1.0)
               : where == 1 ? vec3(0.0, 1.0, 0.0) : where == 2 ? vec3(0.0, 0.0, 1.0) : where == 3 ? vec3(0.0, 1.0, 1.0)
               : where == 4 ? vec3(1.0, 0.0, 0.0) : where == 5 ? vec3(1.0, 1.0, 0.0) : vec3(0.5);
        c = k * (0.25 + 0.75 * clamp(fade, 0.0, 1.0));
    }
    // the picture controls, on the finished picture (before the tube's own raster and edges)
    c = pow(max(c, vec3(0.0)), vec3(gammaPower)) * brightness;
    c += tl * lift * (1.0 - l);
    float sl = 0.5 + 0.5 * cos(6.2831853 * gl_FragCoord.y / max(1.0, scanPeriod));
    c *= 1.0 - scanlines * sl;
    vec2 d = (texcoord0 - 0.5) * vec2(1.0, texSize.y / max(texSize.x, 1.0));
    c *= 1.0 - vignette * smoothstep(0.28, 0.85, length(d));
    if (paperLevels > 1 && fade > 0.25) {
        c = inkLevels(c);       // E Ink's few levels, last: on exactly what reaches the screen
    }
    tex.rgb = c * white;
    fragColor = nitsToDestinationEncoding(tex);
}
