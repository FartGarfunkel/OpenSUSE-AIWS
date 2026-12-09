#version 140
// AIWS Retro: phosphor tint + CRT (scanlines, glow, vignette). GPL-2.0-or-later.
#include "colormanagement.glsl"

uniform sampler2D sampler;
uniform vec4 modulation;
in vec2 texcoord0;
out vec4 fragColor;

uniform vec3 tint;          // phosphor colour, 0..1
uniform float mono;         // 0 = keep colours (accent windows), 1 = phosphor only
uniform float scanlines;    // 0..1
uniform float scanPeriod;   // device pixels per scanline
uniform float vignette;     // 0..1
uniform float glow;         // 0..1
uniform vec2 screenSize;    // the output, device pixels
uniform vec2 texelSize;     // 1 / window texture size

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

void main()
{
    vec4 tex = texture2D(sampler, texcoord0);
    // phosphor bleed: light spreads sideways along the scan line from bright pixels
    if (glow > 0.0) {
        vec3 s = texture2D(sampler, texcoord0 + vec2(texelSize.x, 0.0)).rgb
               + texture2D(sampler, texcoord0 - vec2(texelSize.x, 0.0)).rgb
               + 0.5 * texture2D(sampler, texcoord0 + vec2(2.0 * texelSize.x, 0.0)).rgb
               + 0.5 * texture2D(sampler, texcoord0 - vec2(2.0 * texelSize.x, 0.0)).rgb;
        tex.rgb = max(tex.rgb, tex.rgb + glow * 0.18 * s);
    }
    tex = sourceEncodingToNitsInDestinationColorspace(tex);
    float white = max(1e-4, destinationReferenceLuminance);
    vec3 c = tex.rgb / white;                 // 0..1 relative to reference white
    // a phosphor shows brightness, in its own colour; a faint floor keeps "black" alive
    float l = clamp(luma(c), 0.0, 1.0);
    vec3 phos = tint * (0.04 * tex.a + pow(l, 0.85) * 1.08);
    c = mix(c, phos, mono);
    // scanlines (continuous across windows: screen coordinates)
    float sl = 0.5 + 0.5 * cos(6.2831853 * gl_FragCoord.y / max(1.0, scanPeriod));
    c *= 1.0 - scanlines * sl;
    // vignette: darker toward the edges of the screen
    vec2 uv = gl_FragCoord.xy / max(screenSize, vec2(1.0));
    float d = length((uv - 0.5) * vec2(1.0, screenSize.y / max(screenSize.x, 1.0)));
    c *= 1.0 - vignette * smoothstep(0.30, 0.85, d);
    tex.rgb = c * white;
    tex *= modulation;
    fragColor = nitsToDestinationEncoding(tex);
}
