/**
 * GLSL ES 3.00 programs for the corridor heatmap.
 *
 * All 49 hourly frames live in one RGBA8 2D-array texture (one layer per hour,
 * rgb = wind, rain, snow bytes, a = forecast coverage), uploaded once. The field
 * arrives already refined by a monotone cubic (upsample.ts), so hardware
 * bilinear filtering finishes a smooth surface. Scrubbing the forecast slider
 * only changes three uniforms: the two frames to blend and the blend factor.
 *
 * The weather is interpolated in space and time *before* anything is
 * classified or coloured. Risk is then the maximum over channels of a per-byte
 * lookup supplied by the server, evaluated at every pixel: contours follow the
 * weather smoothly and drift as the slider moves, instead of tracing grid cells
 * or cross-fading between hours.
 */

export const VERTEX_SHADER = /* glsl */ `#version 300 es
uniform mat4 u_matrix;
in vec2 a_position; // Web Mercator, [0, 1]
in vec2 a_uv;
out vec2 v_uv;

void main() {
  v_uv = a_uv;
  gl_Position = u_matrix * vec4(a_position, 0.0, 1.0);
}
`;

export const FRAGMENT_SHADER = /* glsl */ `#version 300 es
precision highp float;
precision highp sampler2DArray;

uniform sampler2DArray u_frames; // rgb = wind, rain, snow bytes; a = 1 where forecast exists
uniform sampler2D u_mask;        // r = 1 inside the corridor
uniform sampler2D u_riskLookup;  // 256×3, r × 255 = risk level of each byte value, per channel
uniform sampler2D u_ramps;       // 256×3 RGBA colour of each byte value, per hazard
uniform vec4 u_riskColors[5];    // straight-alpha RGBA per risk level
uniform float u_frameA;
uniform float u_frameB;
uniform float u_blend;
uniform int u_mode;              // 0 risk, 1 wind, 2 rain, 3 snow
uniform float u_opacity;

in vec2 v_uv;
out vec4 fragColor;

// Row \`row\` of a 256-wide lookup at a (fractional) byte value. Texel i holds
// byte value i, so with u = value / 256 linear filtering steps from entry i - 1
// to entry i exactly at value i: a threshold sits where the server put it.
vec4 lookup(sampler2D table, float value, float row) {
  return texture(table, vec2(value / 256.0, (row + 0.5) / 3.0));
}

float riskLevel(vec3 bytes) {
  float wind = lookup(u_riskLookup, bytes.r, 0.0).r;
  float rain = lookup(u_riskLookup, bytes.g, 1.0).r;
  float snow = lookup(u_riskLookup, bytes.b, 2.0).r;
  return max(wind, max(rain, snow)) * 255.0;
}

// Discrete risk bands with anti-aliased edges: the level is a continuous field
// whose band boundaries sit at half-levels.
vec4 riskColor(float level) {
  float aa = max(fwidth(level), 1e-3);
  vec4 color = u_riskColors[0];
  for (int k = 1; k < 5; k++) {
    float edge = float(k) - 0.5;
    color = mix(color, u_riskColors[k], smoothstep(edge - aa, edge + aa, level));
  }
  return color;
}

void main() {
  vec4 field = mix(
    texture(u_frames, vec3(v_uv, u_frameA)),
    texture(u_frames, vec3(v_uv, u_frameB)),
    u_blend
  );
  // Where data is missing, values were borrowed from neighbours and coverage
  // is zero, so missing areas fade out below without skewing nearby values.
  float coverage = field.a;
  vec3 bytes = field.rgb * 255.0;

  vec4 color;
  if (u_mode == 0) {
    color = riskColor(riskLevel(bytes));
  } else {
    float value = u_mode == 1 ? bytes.r : (u_mode == 2 ? bytes.g : bytes.b);
    color = lookup(u_ramps, value, float(u_mode - 1));
  }

  // No early discard: fwidth above needs every pixel of the quad.
  float inside = texture(u_mask, v_uv).r;
  float alpha = color.a * u_opacity * smoothstep(0.0, 0.55, inside)
    * smoothstep(0.1, 0.6, coverage);
  fragColor = vec4(color.rgb * alpha, alpha); // MapLibre blends premultiplied colour
}
`;
