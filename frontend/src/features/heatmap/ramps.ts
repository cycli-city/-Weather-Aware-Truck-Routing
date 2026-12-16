import type { Hazard, HazardRule, RiskLevel, Rules } from "../../api/types";
import { RISK_LEVELS, RISK_STYLES } from "../../lib/risk";

export type HeatmapMode = "risk" | Hazard;
export const HEATMAP_MODES: readonly HeatmapMode[] = ["risk", "wind", "rain", "snow"];

/** The shader's `u_mode` value for each layer. */
export const MODE_INDEX: Readonly<Record<HeatmapMode, number>> = {
  risk: 0,
  wind: 1,
  rain: 2,
  snow: 3,
};

/** Rows of the hazard colour texture; the same order as the data channels. */
const RAMP_HAZARDS = ["wind", "rain", "snow"] as const satisfies readonly Hazard[];
export const RAMP_WIDTH = 256;
export const RAMP_ROWS = RAMP_HAZARDS.length;

type Rgba = readonly [number, number, number, number];

/** Below the Moderate threshold: a light-to-sky blue wash that grows with the value. */
const CALM_START: Rgba = [186, 230, 253, 0];
const CALM_END: Rgba = [59, 130, 246, 0.42];

function hexToRgb(hex: string): [number, number, number] {
  const value = Number.parseInt(hex.slice(1), 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

/** The level a measurement falls into, using the server's thresholds verbatim. */
export function classify(rule: HazardRule, value: number): RiskLevel {
  let level: RiskLevel = "low";
  for (const threshold of rule.thresholds) {
    const reached = threshold.inclusive ? value >= threshold.value : value > threshold.value;
    if (!reached) break;
    level = threshold.level;
  }
  return level;
}

function mix(a: Rgba, b: Rgba, t: number): Rgba {
  return [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
    a[3] + (b[3] - a[3]) * t,
  ];
}

/** Colour of a measurement: calm wash below Moderate, then the risk palette, deepening within each band. */
export function hazardColor(rule: HazardRule, value: number): Rgba {
  const level = classify(rule, value);
  const bounds = rule.thresholds.map((threshold) => threshold.value);
  const moderateAt = bounds[0] ?? 1;
  if (level === "low")
    return mix(CALM_START, CALM_END, Math.min(1, Math.max(0, value / moderateAt)));

  const index = RISK_LEVELS.indexOf(level);
  const lower = bounds[index - 1] ?? 0;
  const upper = bounds[index] ?? lower * 1.5;
  const progress = upper > lower ? Math.min(1, Math.max(0, (value - lower) / (upper - lower))) : 1;
  const [r, g, b] = hexToRgb(RISK_STYLES[level].color);
  return [r, g, b, RISK_STYLES[level].heatAlpha + 0.12 * progress];
}

/**
 * A 256×3 RGBA lookup texture colouring the byte values of wind, rain and snow
 * (one row each; byte × scale = physical value) for the hazard layers.
 */
export function buildRampTexture(
  rules: Rules,
  scales: { readonly wind: number; readonly rain: number; readonly snow: number },
): Uint8Array {
  const texture = new Uint8Array(RAMP_WIDTH * RAMP_ROWS * 4);
  RAMP_HAZARDS.forEach((hazard, row) => {
    const rule = rules.hazards.find((candidate) => candidate.hazard === hazard);
    if (!rule) return;
    for (let byte = 0; byte < RAMP_WIDTH; byte++) {
      const [r, g, b, a] = hazardColor(rule, byte * scales[hazard]);
      texture.set(
        [Math.round(r), Math.round(g), Math.round(b), Math.round(a * 255)],
        (row * RAMP_WIDTH + byte) * 4,
      );
    }
  });
  return texture;
}

/** Straight-alpha RGBA for each risk level, flattened for a `vec4[5]` uniform. */
export function riskColorUniform(): Float32Array {
  const values = new Float32Array(RISK_LEVELS.length * 4);
  RISK_LEVELS.forEach((level, index) => {
    const [r, g, b] = hexToRgb(RISK_STYLES[level].color);
    values.set([r / 255, g / 255, b / 255, RISK_STYLES[level].heatAlpha], index * 4);
  });
  return values;
}

/** CSS gradient approximating a hazard's ramp from 0 to `max`, for the legend. */
export function legendGradient(rule: HazardRule, max: number, steps = 24): string {
  const stops = Array.from({ length: steps + 1 }, (_, i) => {
    const [r, g, b, a] = hazardColor(rule, (max * i) / steps);
    return `rgba(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)}, ${Math.max(a, 0.08).toFixed(2)}) ${((100 * i) / steps).toFixed(1)}%`;
  });
  return `linear-gradient(90deg, ${stops.join(", ")})`;
}
