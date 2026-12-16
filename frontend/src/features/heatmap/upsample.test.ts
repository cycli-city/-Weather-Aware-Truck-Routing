import { describe, expect, it } from "vitest";

import { monotoneSlopes, refinementFactor, upsampleLayers } from "./upsample";

/** One RGBA layer whose four channels all hold `values` (row-major). */
function layer(values: readonly number[]): Uint8Array {
  return Uint8Array.from(values.flatMap((value) => [value, value, value, value]));
}

/** Channel 0 of a refined layer, as rows of numbers. */
function channelRows(data: Uint8Array, width: number, height: number): number[][] {
  return Array.from({ length: height }, (_, y) =>
    Array.from({ length: width }, (_, x) => data[(y * width + x) * 4] ?? -1),
  );
}

describe("monotoneSlopes", () => {
  it("is zero at local extrema and the harmonic mean of secants elsewhere", () => {
    const slopes = new Float32Array(4);
    monotoneSlopes(Float32Array.from([0, 10, 30, 20]), 4, slopes);
    [10, (2 * 10 * 20) / 30, 0, -10].forEach((expected, i) => {
      expect(slopes[i]).toBeCloseTo(expected, 5);
    });
  });
});

describe("upsampleLayers", () => {
  it("refines each axis by the factor, keeping layers and channels", () => {
    const source = Uint8Array.from({ length: 3 * 2 * 2 * 4 }, (_, i) => i % 251);
    expect(upsampleLayers(source, 3, 2, 2, 4)).toHaveLength(12 * 8 * 2 * 4);
  });

  it("reproduces a linear ramp exactly between the outermost cell centres", () => {
    const rows = channelRows(upsampleLayers(layer([0, 40, 80, 120]), 4, 1, 1, 2), 8, 1);
    // Output texel j sits at (j + 0.5) / 2 − 0.5 cells: −0.25, 0.25, 0.75, …
    expect(rows[0]).toEqual([0, 10, 30, 50, 70, 90, 110, 120]);
  });

  it("never overshoots a step: values stay within the data and monotone", () => {
    const step = [0, 0, 0, 255, 255, 255];
    const [row] = channelRows(upsampleLayers(layer(step), 6, 1, 1, 4), 24, 1);
    expect(Math.min(...row!)).toBe(0);
    expect(Math.max(...row!)).toBe(255);
    for (let i = 1; i < row!.length; i++) expect(row![i]).toBeGreaterThanOrEqual(row![i - 1]!);
  });

  it("does not round off a peak or invent one next to it", () => {
    const [row] = channelRows(upsampleLayers(layer([10, 10, 200, 10, 10]), 5, 1, 1, 4), 20, 1);
    expect(Math.max(...row!)).toBeLessThanOrEqual(200);
    expect(Math.max(...row!)).toBeGreaterThan(190); // texels nearest the peak's centre
    expect(Math.min(...row!)).toBe(10);
  });

  it("is separable: a plane stays a plane", () => {
    const plane = [0, 20, 40, 30, 50, 70, 60, 80, 100]; // 3×3, z = 20x + 30y
    const rows = channelRows(upsampleLayers(layer(plane), 3, 3, 1, 2), 6, 6);
    expect(rows[1]).toEqual([8, 13, 23, 33, 43, 48]); // y = 0.25: z = 20x + 7.5
    // x = 0.75 down the column; y is clamped to [0, 2] at the edges.
    expect(rows.map((row) => row[2])).toEqual([15, 23, 38, 53, 68, 75]);
  });

  it("handles single-cell axes as constants and factor 1 as a copy", () => {
    expect([...upsampleLayers(layer([77]), 1, 1, 1, 3)]).toEqual(Array(9 * 4).fill(77));
    const source = layer([1, 2, 3, 4]);
    const copy = upsampleLayers(source, 2, 2, 1, 1);
    expect(copy).toEqual(source);
    expect(copy).not.toBe(source);
  });
});

describe("refinementFactor", () => {
  it("refines up to 4× within the texel budget", () => {
    expect(refinementFactor(22, 15)).toBe(4);
    expect(refinementFactor(100, 100)).toBe(2);
    expect(refinementFactor(300, 300)).toBe(1);
  });
});
