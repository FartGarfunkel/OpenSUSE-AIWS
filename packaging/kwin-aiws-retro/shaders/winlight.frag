#version 140
// AIWS Retro: how light each app window is on the whole - one texel per window rect, the
// mask's lightness averaged over it. e-paper turns a light app dark, never a white card in
// a dark app (a QR code there keeps its dark modules on light, so a phone can scan it).
// GPL-2.0-or-later.
uniform sampler2D sampler;  // the picture mask (g: how light each 8 x 8 block is)
uniform vec2 sceneSize;     // the screen's texture, pixels
uniform vec4 rects[32];     // the windows in that texture (device px, top-left origin: x0 y0 x1 y1)
uniform int count;
uniform int flipY;          // 1: device y counts down from the top of the texture
out vec4 fragColor;

void main()
{
    int i = int(floor(gl_FragCoord.x));
    if (i >= count) {
        fragColor = vec4(1.0);
        return;
    }
    vec4 r = rects[i];
    float sum = 0.0;
    for (int y = 0; y < 12; ++y) {
        for (int x = 0; x < 12; ++x) {
            vec2 p = vec2(mix(r.x, r.z, (float(x) + 0.5) / 12.0), mix(r.y, r.w, (float(y) + 0.5) / 12.0));
            if (flipY == 1) {
                p.y = sceneSize.y - p.y;
            }
            sum += texture(sampler, p / sceneSize).g;
        }
    }
    fragColor = vec4(sum / 144.0, 0.0, 0.0, 1.0);
}
