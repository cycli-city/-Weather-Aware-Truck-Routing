import { describe, expect, it } from "vitest";

import type { HazardRule } from "../../api/types";
import { rulesFixture } from "../../test/fixtures";
import {
  RAMP_ROWS,
  RAMP_WIDTH,
  buildRampTexture,
  classify,
  hazardColor,
  legendGradient,
} from "./ramps";

const rule = (hazard: string): HazardRule => {
  const found = rulesFixture.hazards.find((candidate) => candidate.hazard === hazard);
  if (!found) throw new Error(`missing ${hazard}`);
  return found;
};

describe("classify (server thresholds, same boundary semantics as the backend)", () => {
  it.each([
    ["wind", 24.99, "low"],
    ["wind", 25, "moderate"],
    ["wind", 34.99, "moderate"],
    ["wind", 35, "high"],
    ["wind", 55, "no_travel"],
    ["rain", 0.1, "moderate"],
    ["rain", 0.25, "moderate"],
    ["rain", 0.2501, "high"],
    ["rain", 1, "severe"],
    ["rain", 1.0001, "no_travel"],
    ["snow", 0.5, "moderate"],
    ["snow", 3, "severe"],
    ["snow", 3.01, "no_travel"],
  ] as const)("%s %d → %s", (hazard, value, expected) => {
    expect(classify(rule(hazard), value)).toBe(expected);
  });
});

describe("colour ramps", () => {
  it("is transparent at zero and opaque in dangerous bands", () => {
    expect(hazardColor(rule("wind"), 0)[3]).toBe(0);
    expect(hazardColor(rule("wind"), 60)[3]).toBeGreaterThan(0.6);
  });

  it("builds a 256×3 RGBA lookup texture, one row per hazard", () => {
    const texture = buildRampTexture(rulesFixture, { wind: 0.5, rain: 0.005, snow: 0.02 });
    expect(RAMP_ROWS).toBe(3);
    expect(texture).toHaveLength(RAMP_WIDTH * RAMP_ROWS * 4);
    // Byte 50 of the wind row (row 0) is 25 mph: the first Moderate value (amber).
    const offset = 50 * 4;
    expect([...texture.slice(offset, offset + 3)]).toEqual([224, 168, 0]);
    // Byte 101 of the snow row (row 2) is 2.02 in/hr: Severe (red).
    const snow = (2 * RAMP_WIDTH + 101) * 4;
    expect([...texture.slice(snow, snow + 3)]).toEqual([214, 51, 74]);
  });

  it("renders a CSS gradient for the legend", () => {
    expect(legendGradient(rule("snow"), 3.6)).toMatch(/^linear-gradient\(90deg, rgba\(/);
  });
});
