#version 140
// AIWS Retro: the picture mask over time - a picture shows at once, and fades out over a few
// frames, so the moving parts of a video (a cloud, a wave) don't blink. GPL-2.0-or-later.
uniform sampler2D sampler;  // this frame's mask
uniform sampler2D previous; // the mask shown last frame
uniform vec2 maskSize;
uniform float decay;        // how much of last frame's picture stays (0..1)
out vec4 fragColor;

void main()
{
    vec2 uv = gl_FragCoord.xy / maskSize;
    vec4 now = texture(sampler, uv);
    float was = texture(previous, uv).r;
    fragColor = vec4(max(now.r, was * decay), now.g, now.b, now.a);
}
