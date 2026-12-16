import { describe, expect, it } from "vitest";

import type { CorridorForecast } from "../../api/types";
import { corridorFixture } from "../../test/fixtures";
import {
  CHANNEL_ORDER,
  LOOKUP_WIDTH,
  MASK_UPSAMPLE,
  decodeCorridorForecast,
  upsampleMask,
} from "./decode";

const CHANNELS = CHANNEL_ORDER.length;

function activeCells(payload: CorridorForecast): Uint32Array {
  const bytes = Uint8Array.from(atob(payload.cells), (char) => char.charCodeAt(0));
  return new Uint32Array(bytes.buffer);
}

describe("decodeCorridorForecast", () => {
  // At one texel per cell the field texture is the grid itself, which makes
  // the scatter and fill steps easy to inspect.
  const grid = decodeCorridorForecast(corridorFixture, { maxFieldTexels: 1 });
  const cells = activeCells(corridorFixture);
  const cellCount = grid.columns * grid.rows;
  const texel = (frames: Uint8Array, frame: number, cell: number) => {
    const offset = (frame * cellCount + cell) * 4;
    return [...frames.slice(offset, offset + 4)];
  };

  it("lays frames out as full-field RGBA layers, refined within the texel budget", () => {
    const refined = decodeCorridorForecast(corridorFixture);
    expect(refined.frameCount).toBe(49);
    expect([refined.fieldWidth, refined.fieldHeight]).toEqual([grid.columns * 4, grid.rows * 4]);
    expect(refined.frames).toHaveLength(
      refined.frameCount * refined.fieldWidth * refined.fieldHeight * 4,
    );
    expect(refined.mask).toHaveLength(cellCount * MASK_UPSAMPLE * MASK_UPSAMPLE);
    expect(refined.stepMs).toBe(3_600_000);
  });

  it("scatters each active cell's bytes to its grid position, marked as covered", () => {
    const packed = Uint8Array.from(atob(corridorFixture.frames), (char) => char.charCodeAt(0));
    const [frame, active] = [7, 3];
    const source = (frame * cells.length + active) * CHANNELS;
    expect(texel(grid.frames, frame, cells[active]!)).toEqual([
      ...packed.slice(source, source + CHANNELS),
      255,
    ]);
  });

  it("marks cell-hours with missing data uncovered, borrowing a neighbour's values", () => {
    const packed = Uint8Array.from(atob(corridorFixture.frames), (char) => char.charCodeAt(0));
    packed[CHANNELS * 2 + 1] = corridorFixture.missing_value; // frame 0, active cell 2, rain
    const gappy = decodeCorridorForecast(
      { ...corridorFixture, frames: btoa(String.fromCharCode(...packed)) },
      { maxFieldTexels: 1 },
    );
    const cell = cells[2]!;
    const [wind, rain, snow, coverage] = texel(gappy.frames, 0, cell);
    expect(coverage).toBe(0);
    const neighbours = [-grid.columns - 1, -grid.columns, -grid.columns + 1, -1, 1]
      .concat([grid.columns - 1, grid.columns, grid.columns + 1])
      .map((offset) => texel(gappy.frames, 0, cell + offset))
      .filter((values) => values[3] === 255)
      .map((values) => values.slice(0, 3));
    expect(neighbours).toContainEqual([wind, rain, snow]);
  });

  it("builds one risk lookup row per channel from the server's tables", () => {
    expect(grid.riskLookup).toHaveLength(LOOKUP_WIDTH * CHANNELS);
    corridorFixture.channels.forEach((channel, row) => {
      const decoded = grid.riskLookup.subarray(row * LOOKUP_WIDTH, (row + 1) * LOOKUP_WIDTH);
      expect([...decoded.subarray(0, LOOKUP_WIDTH - 1)]).toEqual(channel.risk_levels);
      expect(decoded[LOOKUP_WIDTH - 1]).toBe(channel.risk_levels.at(-1));
    });
    // Wind 25 mph (byte 50) is the first Moderate value.
    expect(grid.riskLookup[49]).toBe(0);
    expect(grid.riskLookup[50]).toBe(1);
  });

  it("copies values into the margin around the corridor (for edge filtering)", () => {
    const inside = cells[0]!;
    const outsideNeighbour = [
      inside - 1,
      inside + 1,
      inside - grid.columns,
      inside + grid.columns,
    ].find((candidate) => !cells.includes(candidate));
    expect(outsideNeighbour).toBeDefined();
    expect(texel(grid.frames, 0, outsideNeighbour!)[3]).toBe(255);
  });

  it("rejects payloads whose channels are not in the expected order", () => {
    const shuffled = { ...corridorFixture, channels: [...corridorFixture.channels].reverse() };
    expect(() => decodeCorridorForecast(shuffled)).toThrow("Unexpected heatmap channels");
  });

  it("rejects payloads whose size does not match their declared shape", () => {
    const truncated = { ...corridorFixture, frames: corridorFixture.frames.slice(0, 400) };
    expect(() => decodeCorridorForecast(truncated)).toThrow("does not match");
  });
});

describe("upsampleMask", () => {
  // A 7x7 grid whose central 3x3 block is inside the corridor.
  const mask = Uint8Array.from({ length: 49 }, (_, i) => {
    const [row, column] = [Math.floor(i / 7), i % 7];
    return row >= 2 && row <= 4 && column >= 2 && column <= 4 ? 255 : 0;
  });
  const fine = upsampleMask(mask, 7, 7, 4);
  const at = (x: number, y: number) => fine[y * 28 + x]!;

  it("upsamples by the requested factor", () => {
    expect(fine).toHaveLength(28 * 28);
  });

  it("keeps the interior solid and the far exterior empty", () => {
    expect(at(14, 14)).toBe(255);
    expect(at(0, 0)).toBe(0);
  });

  it("falls off smoothly across the edge", () => {
    const profile = [8, 10, 12, 14].map((x) => at(x, 14));
    expect(profile[0]).toBeLessThan(profile[1]!);
    expect(profile[1]).toBeLessThan(profile[2]!);
    expect(profile[2]).toBeLessThanOrEqual(profile[3]!);
  });
});
