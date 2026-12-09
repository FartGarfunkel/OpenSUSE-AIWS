#version 140
// AIWS Retro: each app window on the whole - one texel per window rect, from the mask's
// lightness (one value per 8 x 8 block, so grain and text are averaged away):
//   r: how light the window is on the whole - e-paper turns a light app dark, never a white
//      card in a dark app (a QR code there stays scannable)
//   g: its background - the most common dark lightness among its blocks (the background
//      you see most of: a page, not its darker toolbar), shifted to the see-through tone, so
//      every app's background looks like the Control Center's, whatever grey it paints
// GPL-2.0-or-later.
uniform sampler2D sampler;  // the picture mask (g: how light each 8 x 8 block is, sRGB)
uniform vec2 sceneSize;     // the screen's texture, pixels
uniform vec4 rects[64];     // the windows in that texture, topmost first (device px, top-left origin: x0 y0 x1 y1)
uniform int count;
uniform int flipY;          // 1: device y counts down from the top of the texture
out vec4 fragColor;

void main()
{
    int i = int(floor(gl_FragCoord.x));
    if (i >= count) {
        fragColor = vec4(1.0, 0.0, 0.0, 1.0);
        return;
    }
    vec4 r = rects[i];
    float sum = 0.0;
    float seenSamples = 0.0;    // only where this window is the one on top (not under another)
    float bins[16];
    float sums[16];             // the samples' own lightness per bin (the estimate is their mean)
    for (int k = 0; k < 16; ++k) {
        bins[k] = 0.0;
        sums[k] = 0.0;
    }
    for (int y = 0; y < 12; ++y) {
        for (int x = 0; x < 12; ++x) {
            vec2 p = vec2(mix(r.x, r.z, (float(x) + 0.5) / 12.0), mix(r.y, r.w, (float(y) + 0.5) / 12.0));
            bool covered = false;
            for (int j = 0; j < 64; ++j) {
                if (j >= i) break;
                vec4 o = rects[j];
                if (p.x >= o.x && p.x < o.z && p.y >= o.y && p.y < o.w) {
                    covered = true;
                    break;
                }
            }
            if (covered) {
                continue;
            }
            seenSamples += 1.0;
            if (flipY == 1) {
                p.y = sceneSize.y - p.y;
            }
            float g = texture(sampler, p / sceneSize).g;
            sum += g;
            int b = int(clamp(floor(g * 32.0), 0.0, 15.0));          // 0 .. 0.5 in 1/32 steps
            bins[b] += 1.0;
            sums[b] += g;
        }
    }
    // the most common dark level among dark-theme backgrounds (below 0.25: YouTube 0.06,
    // Dark Reader 0.10, Google Messages 0.12, Discord 0.20, Vivaldi 0.21 - not a video's
    // mid-tones); if none is common (a light app, a picture), the 25th percentile
    if (seenSamples < 8.0) {
        fragColor = vec4(0.0, 0.5, 0.0, 1.0);      // hardly visible: no shift, no e-paper
        return;
    }
    int mode = 0;
    for (int k = 1; k < 8; ++k) {
        if (bins[k] > bins[mode]) {
            mode = k;
        }
    }
    float bg = 0.5;
    if (bins[mode] >= 0.14 * seenSamples) {
        // the mean of the samples at that level and just around it (not a bin's centre: at
        // these dark levels a bin's width would leave the background visibly too light)
        float n = bins[mode] + bins[mode + 1] + (mode > 0 ? bins[mode - 1] : 0.0);
        float s = sums[mode] + sums[mode + 1] + (mode > 0 ? sums[mode - 1] : 0.0);
        bg = s / max(n, 1.0);
    } else {
        float seen = 0.0;
        for (int k = 0; k < 16; ++k) {
            if (seen + bins[k] >= 0.25 * seenSamples) {
                bg = (float(k) + (0.25 * seenSamples - seen) / max(bins[k], 1.0)) / 32.0;
                break;
            }
            seen += bins[k];
        }
    }
    fragColor = vec4(sum / seenSamples, bg, 0.0, 1.0);
}
