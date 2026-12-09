#version 140
// AIWS Retro: where the pictures are. One texel per 8 x 8 block of the screen: how much
// fine colour texture the block has (photos, video, artwork) - an app's interface is flat
// colours and text. Also how light each block is. GPL-2.0-or-later.
uniform sampler2D sampler;  // the screen
uniform vec2 sceneSize;     // its size, pixels
uniform vec2 maskSize;      // this mask's size, texels
out vec4 fragColor;

void main()
{
    vec2 cell = floor(gl_FragCoord.xy);
    vec2 block = sceneSize / maskSize;
    vec3 s = vec3(0.0);
    vec3 s2 = vec3(0.0);
    float sat = 0.0;
    for (int j = 0; j < 4; ++j) {
        for (int i = 0; i < 4; ++i) {
            vec2 p = (cell + (vec2(float(i), float(j)) + 0.5) / 4.0) * block;
            vec3 c = texture(sampler, p / sceneSize).rgb;
            vec2 ch = vec2(c.r - c.g, 0.5 * (c.r + c.g) - c.b);     // colour, apart from brightness
            vec3 v = vec3(dot(c, vec3(0.299, 0.587, 0.114)), ch);
            s += v;
            s2 += v * v;
            sat += length(ch);
        }
    }
    s /= 16.0;
    s2 /= 16.0;
    sat /= 16.0;
    vec3 var = max(s2 - s * s, vec3(0.0));
    float texture_ = var.y + var.z + 0.3 * var.x;
    // textured and coloured: a picture. Flat colour, grey text and lines: an interface
    // (an interface's flat colour has none at all; even a calm sky or a gradient has some)
    float picture = smoothstep(0.000005, 0.0004, texture_) * smoothstep(0.02, 0.08, sat);
    // a photo's colourless parts (sky, cloud, haze, snow): smooth shading, unlike an
    // interface's flat colour and its sharp text
    float smoothGrey = smoothstep(0.0000015, 0.00002, var.x) * (1.0 - smoothstep(0.004, 0.02, var.x));
    picture = max(picture, smoothGrey);
    // g: how light the block is (a white page, a light app: e-paper turns it dark)
    fragColor = vec4(picture, s.x, 0.0, 1.0);
}
