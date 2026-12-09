#version 140
// AIWS Retro: where the pictures are. One texel per 8 x 8 block of the screen.
//   r: a picture starts here - fine colour texture (photos, video, artwork); an app's
//      interface is flat colours and text, and anything in the phosphor's own hue (its
//      text, lines and icons) is interface whatever its texture
//   g: how light the block is (a white page, a light app: e-paper turns it dark)
//   b: how much of the block is page - flat, colourless background (a dark page or panel;
//      outside browsers a light one too). A picture fills its whole rectangle up to the
//      page around it (morph.frag), so a video's flat parts show like the rest of it.
// GPL-2.0-or-later.
uniform sampler2D sampler;  // the screen
uniform vec2 sceneSize;     // its size, pixels
uniform vec2 maskSize;      // this mask's size, texels
uniform vec2 tintDir;       // the phosphor's hue in the chroma plane (unit; 0 for a white phosphor)
uniform vec4 webRects[32];  // browsers' windows (device px, top-left origin: x0 y0 x1 y1)
uniform int webCount;
uniform int flipY;          // 1: device y counts down from the top of the texture
uniform vec3 tintLin;       // the phosphor, linear (its own hue is no colour: see retro.frag colourWeight)
out vec4 fragColor;

vec2 chroma(vec3 c) { return vec2(c.r - c.g, 0.5 * (c.r + c.g) - c.b); }

// colour apart from the phosphor's own hue (a phosphor interface at any brightness has none)
vec2 offTint(vec2 ch) { return ch - max(dot(ch, tintDir), 0.0) * tintDir; }

// Oklab chroma, apart from the phosphor's own hue (retro.frag colourWeight)
float oklabColour(vec3 lin, vec3 tlab)
{
    vec3 lms = pow(max(vec3(dot(lin, vec3(0.4122214708, 0.5363325363, 0.0514459929)),
                            dot(lin, vec3(0.2119034982, 0.6806995451, 0.1073969566)),
                            dot(lin, vec3(0.0883024619, 0.2817188376, 0.6299787005))), vec3(0.0)), vec3(1.0 / 3.0));
    vec2 ab = vec2(dot(lms, vec3(1.9779984951, -2.4285922050, 0.4505937099)),
                   dot(lms, vec3(0.0259040371, 0.7827717662, -0.8086757660)));
    float away = 1.0;
    if (length(tlab.yz) > 0.05) {
        float d = abs(atan(ab.y, ab.x) - atan(tlab.z, tlab.y));
        away = smoothstep(0.2618, 0.6109, min(d, 6.2831853 - d));
    }
    return length(ab) * away;
}

vec3 tintOklab(vec3 lin)
{
    vec3 lms = pow(max(vec3(dot(lin, vec3(0.4122214708, 0.5363325363, 0.0514459929)),
                            dot(lin, vec3(0.2119034982, 0.6806995451, 0.1073969566)),
                            dot(lin, vec3(0.0883024619, 0.2817188376, 0.6299787005))), vec3(0.0)), vec3(1.0 / 3.0));
    return vec3(0.0, dot(lms, vec3(1.9779984951, -2.4285922050, 0.4505937099)),
                dot(lms, vec3(0.0259040371, 0.7827717662, -0.8086757660)));
}

bool inBrowser(vec2 p)
{
    for (int i = 0; i < 32; ++i) {
        if (i >= webCount) break;
        vec4 r = webRects[i];
        if (p.x >= r.x && p.x < r.z && p.y >= r.y && p.y < r.w) return true;
    }
    return false;
}

void main()
{
    vec2 cell = floor(gl_FragCoord.xy);
    vec2 block = sceneSize / maskSize;
    vec2 centre = (cell + 0.5) * block;
    bool web = inBrowser(vec2(centre.x, flipY == 1 ? sceneSize.y - centre.y : centre.y));
    vec3 s = vec3(0.0);
    vec3 s2 = vec3(0.0);
    float sat = 0.0;
    float page = 0.0;
    float colourful = 0.0;      // a: how colourful the block is (Oklab chroma, not the phosphor's hue)
    vec3 tlab = tintOklab(tintLin);
    for (int j = 0; j < 4; ++j) {
        for (int i = 0; i < 4; ++i) {
            vec2 p = (cell + (vec2(float(i), float(j)) + 0.5) / 4.0) * block;
            vec3 c = texture(sampler, p / sceneSize).rgb;
            colourful += oklabColour(pow(max(c, vec3(0.0)), vec3(2.2)), tlab);
            vec2 ch = offTint(chroma(c));
            float y = dot(c, vec3(0.299, 0.587, 0.114));
            vec3 v = vec3(y, ch);
            s += v;
            s2 += v * v;
            sat += length(ch);
            // page: flat (the same two pixels on, right and down) and colourless
            vec3 cx = texture(sampler, (p + vec2(2.0, 0.0)) / sceneSize).rgb;
            vec3 cy = texture(sampler, (p + vec2(0.0, 2.0)) / sceneSize).rgb;
            vec3 d = max(abs(cx - c), abs(cy - c));
            bool flat_ = max(d.r, max(d.g, d.b)) < 2.5 / 255.0;
            bool grey = length(ch) < 0.04;
            // in a browser only a dark page is page (Dark Reader's, YouTube's, GitHub's: all
            // darker than 0.15, some a little blue): a lighter flat area there is the inside of
            // a picture or video (a game's grey wall, a white window in it)
            if (flat_ && (web ? y < 0.15 : grey || y < 0.15)) page += 1.0;
        }
    }
    s /= 16.0;
    s2 /= 16.0;
    sat /= 16.0;
    page /= 16.0;
    vec3 var = max(s2 - s * s, vec3(0.0));
    float texture_ = var.y + var.z + 0.3 * var.x;
    // textured and coloured: a picture. Flat colour, grey text and lines: an interface
    // (an interface's flat colour has none at all; even a calm sky or a gradient has some)
    float picture = smoothstep(0.000005, 0.0004, texture_) * smoothstep(0.02, 0.08, sat);
    // a photo's colourless parts (sky, cloud, haze, snow): smooth shading, unlike an
    // interface's flat colour and its sharp text
    float smoothGrey = smoothstep(0.0000015, 0.00002, var.x) * (1.0 - smoothstep(0.004, 0.02, var.x));
    picture = max(picture, smoothGrey);
    // mostly page (a blurred desktop behind a see-through window, a gap): never a start
    picture *= 1.0 - smoothstep(0.35, 0.5, page);
    fragColor = vec4(picture, s.x, page, clamp(colourful / 16.0 * 4.0, 0.0, 1.0));   // a stored x4
}
