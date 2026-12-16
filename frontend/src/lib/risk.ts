import type { RiskLevel } from "../api/types";

export const RISK_LEVELS = [
  "low",
  "moderate",
  "high",
  "severe",
  "no_travel",
] as const satisfies readonly RiskLevel[];

export interface RiskStyle {
  readonly label: string;
  readonly score: number;
  /** Map/line colour (also used for chart fills). */
  readonly color: string;
  /** Tinted badge background. */
  readonly soft: string;
  /** Badge text colour (WCAG AA on `soft`). */
  readonly ink: string;
  /** Heatmap opacity: calm weather stays see-through, danger is opaque. */
  readonly heatAlpha: number;
}

/**
 * The single source of truth for risk colours: used by React components (via
 * CSS custom properties, see `applyRiskCssVariables`), map layers and the
 * WebGL heatmap. The ramp darkens monotonically from Moderate to No Travel so
 * levels stay distinguishable for colour-vision deficiencies, and every place
 * that shows a colour also shows the level's name.
 */
export const RISK_STYLES: Readonly<Record<RiskLevel, RiskStyle>> = {
  low: {
    label: "Low",
    score: 0,
    color: "#2f9e5a",
    soft: "#e4f5ea",
    ink: "#17603a",
    heatAlpha: 0.16,
  },
  moderate: {
    label: "Moderate",
    score: 1,
    color: "#e0a800",
    soft: "#fdf3d3",
    ink: "#7a5900",
    heatAlpha: 0.42,
  },
  high: {
    label: "High",
    score: 2,
    color: "#f07b1d",
    soft: "#feead9",
    ink: "#9a4407",
    heatAlpha: 0.52,
  },
  severe: {
    label: "Severe",
    score: 3,
    color: "#d6334a",
    soft: "#fbe3e6",
    ink: "#9c1c2f",
    heatAlpha: 0.6,
  },
  no_travel: {
    label: "No Travel",
    score: 4,
    color: "#6d28d9",
    soft: "#ede5fb",
    ink: "#4c1d95",
    heatAlpha: 0.68,
  },
};

export const UNKNOWN_RISK_COLOR = "#94a3b8";

export function riskLevelFromScore(score: number): RiskLevel {
  const level = RISK_LEVELS[Math.max(0, Math.min(RISK_LEVELS.length - 1, Math.round(score)))];
  return level ?? "low";
}

/** Expose the palette to CSS as `--risk-<level>`, `--risk-<level>-soft`, `--risk-<level>-ink`. */
export function applyRiskCssVariables(root: HTMLElement = document.documentElement): void {
  for (const level of RISK_LEVELS) {
    const style = RISK_STYLES[level];
    root.style.setProperty(`--risk-${level}`, style.color);
    root.style.setProperty(`--risk-${level}-soft`, style.soft);
    root.style.setProperty(`--risk-${level}-ink`, style.ink);
  }
}
