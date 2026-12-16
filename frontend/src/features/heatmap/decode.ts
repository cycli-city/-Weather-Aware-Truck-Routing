import type { CorridorForecast } from "../../api/types";
import { refinementFactor, upsampleLayers } from "./upsample";

/** Mask texels per grid cell along each axis. */
export const MASK_UPSAMPLE = 4;

/** The byte channels sent by the API, in order; they become texture channels r, g, b. */
export const CHANNEL_ORDER = ["wind_mph", "rain_in_hr", "snow_in_hr"] as const;
const CHANNELS = CHANNEL_ORDER.length;

/** Entries per lookup-table row: one per byte value. */
export const LOOKUP_WIDTH = 256;

/** Texel layout: RGBA = (wind, rain, snow, coverage). */
const COVERAGE = 3;

/** Decoded corridor forecast, laid out exactly as the GPU textures expect. */
export interface HeatmapGrid {
  /** Grid cells along each axis (the field texture is finer, see `fieldWidth`). */
  readonly columns: number;
  readonly rows: number;
  readonly frameCount: number;
  readonly bounds: { west: number; south: number; east: number; north: number };
  /** Valid time of frame 0 (epoch ms) and the spacing between frames. */
  readonly startMs: number;
  readonly stepMs: number;
  /**
   * The weather field, refined from grid cells by a monotone cubic (see
   * upsample.ts): `fieldWidth × fieldHeight` RGBA texels per frame = (wind,
   * rain, snow, coverage), frame-major, rows north→south. Coverage is 255 where
   * the forecast exists and falls to 0 where it is missing; values there are
   * borrowed from neighbours, so nothing drags the interpolation toward zero.
   */
  readonly frames: Uint8Array;
  readonly fieldWidth: number;
  readonly fieldHeight: number;
  /**
   * `LOOKUP_WIDTH`×3 risk levels (0–4): row c holds the level of each byte value
   * of channel c on its own, at the trip's load. A pixel's risk is the maximum
   * over channels, so the browser classifies without any rules of its own.
   */
  readonly riskLookup: Uint8Array;
  /**
   * Corridor coverage (0–255) at `MASK_UPSAMPLE`× the grid resolution, with
   * softened edges so the corridor reads as a smooth shape, not cell squares.
   */
  readonly mask: Uint8Array;
  readonly maskWidth: number;
  readonly maskHeight: number;
  /** Physical value = byte × scale, for the three weather channels. */
  readonly scales: { readonly wind: number; readonly rain: number; readonly snow: number };
}

export interface DecodeOptions {
  /** Texel budget per frame for the refined field (bounds GPU memory and decode time). */
  readonly maxFieldTexels?: number;
}

function decodeBase64(encoded: string): Uint8Array {
  const binary = atob(encoded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

function decodeCellIndices(encoded: string): Uint32Array {
  const bytes = decodeBase64(encoded);
  const view = new DataView(bytes.buffer);
  return Uint32Array.from({ length: bytes.length / 4 }, (_, i) => view.getUint32(i * 4, true));
}

export function decodeCorridorForecast(
  payload: CorridorForecast,
  { maxFieldTexels }: DecodeOptions = {},
): HeatmapGrid {
  const names = payload.channels.map((channel) => channel.name);
  if (names.join() !== CHANNEL_ORDER.join()) {
    throw new Error(`Unexpected heatmap channels: ${names.join(", ")}`);
  }
  const { columns, rows } = payload.grid;
  const frameCount = payload.frame_count;
  const cells = decodeCellIndices(payload.cells);
  const packed = decodeBase64(payload.frames);
  if (packed.length !== frameCount * cells.length * CHANNELS) {
    throw new Error("Heatmap payload size does not match its declared shape.");
  }

  const mask = new Uint8Array(columns * rows);
  for (const cell of cells) mask[cell] = 255;
  const coarse = scatterFrames(packed, cells, columns * rows, frameCount, payload.missing_value);
  dilateIntoMargin(coarse, mask, columns, rows, frameCount);
  borrowMissingValues(coarse, columns, rows, frameCount);
  const factor = refinementFactor(columns, rows, maxFieldTexels);

  const scale = (name: string) =>
    payload.channels.find((channel) => channel.name === name)?.scale ?? 1;
  return {
    columns,
    rows,
    frameCount,
    bounds: payload.grid,
    startMs: Date.parse(payload.start_time),
    stepMs: payload.step_s * 1000,
    frames: upsampleLayers(coarse, columns, rows, frameCount, factor),
    fieldWidth: columns * factor,
    fieldHeight: rows * factor,
    riskLookup: riskLookupTable(payload),
    mask: upsampleMask(mask, columns, rows, MASK_UPSAMPLE),
    maskWidth: columns * MASK_UPSAMPLE,
    maskHeight: rows * MASK_UPSAMPLE,
    scales: { wind: scale("wind_mph"), rain: scale("rain_in_hr"), snow: scale("snow_in_hr") },
  };
}

/** Full-grid RGBA layers from the per-active-cell payload; uncovered texels stay zero. */
function scatterFrames(
  packed: Uint8Array,
  cells: Uint32Array,
  cellCount: number,
  frameCount: number,
  missing: number,
): Uint8Array {
  const frames = new Uint8Array(frameCount * cellCount * 4);
  cells.forEach((cell, active) => {
    for (let frame = 0; frame < frameCount; frame++) {
      const source = (frame * cells.length + active) * CHANNELS;
      const values = packed.subarray(source, source + CHANNELS);
      // A cell-hour with any value missing stays uncovered: "no data".
      if (values.includes(missing)) continue;
      const target = (frame * cellCount + cell) * 4;
      frames.set(values, target);
      frames[target + COVERAGE] = 255;
    }
  });
  return frames;
}

function riskLookupTable(payload: CorridorForecast): Uint8Array {
  const table = new Uint8Array(LOOKUP_WIDTH * CHANNELS);
  payload.channels.forEach((channel, row) => {
    const levels = channel.risk_levels;
    if (levels.length !== LOOKUP_WIDTH - 1) {
      throw new Error(`Risk lookup for ${channel.name} has ${String(levels.length)} entries.`);
    }
    table.set(levels, row * LOOKUP_WIDTH);
    // The missing-value byte has no level; repeat the last one so filtering at
    // the very top of the range stays flat.
    table[row * LOOKUP_WIDTH + LOOKUP_WIDTH - 1] = levels[levels.length - 1] ?? 0;
  });
  return table;
}

/**
 * Copy each corridor cell's texel (values and coverage) into adjacent outside
 * cells. Interpolation blends neighbouring texels, so without this the
 * corridor's edge would fade toward calm instead of the real values (the mask
 * still hides the margin).
 */
function dilateIntoMargin(
  frames: Uint8Array,
  mask: Uint8Array,
  columns: number,
  rows: number,
  frameCount: number,
): void {
  const cellCount = columns * rows;
  const sources: (readonly [cell: number, neighbour: number])[] = [];
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      const cell = row * columns + column;
      if (mask[cell]) continue;
      const neighbour = firstNeighbour(columns, rows, row, column, (other) => mask[other] === 255);
      if (neighbour >= 0) sources.push([cell, neighbour]);
    }
  }
  for (let frame = 0; frame < frameCount; frame++) {
    const offset = frame * cellCount * 4;
    for (const [cell, neighbour] of sources) {
      const from = offset + neighbour * 4;
      frames.copyWithin(offset + cell * 4, from, from + 4);
    }
  }
}

function firstNeighbour(
  columns: number,
  rows: number,
  row: number,
  column: number,
  accept: (cell: number) => boolean,
): number {
  for (let dy = -1; dy <= 1; dy++) {
    for (let dx = -1; dx <= 1; dx++) {
      const r = row + dy;
      const c = column + dx;
      if ((dx || dy) && r >= 0 && r < rows && c >= 0 && c < columns && accept(r * columns + c)) {
        return r * columns + c;
      }
    }
  }
  return -1;
}

/**
 * Give each uncovered texel the values of a covered neighbour in the same frame,
 * leaving its coverage at zero. Missing data then fades out through coverage
 * alone, instead of also pulling nearby values toward zero.
 */
function borrowMissingValues(
  frames: Uint8Array,
  columns: number,
  rows: number,
  frameCount: number,
): void {
  const cellCount = columns * rows;
  for (let frame = 0; frame < frameCount; frame++) {
    const base = frame * cellCount * 4;
    const covered = (cell: number) => frames[base + cell * 4 + COVERAGE] === 255;
    for (let row = 0; row < rows; row++) {
      for (let column = 0; column < columns; column++) {
        const cell = row * columns + column;
        if (covered(cell)) continue;
        const neighbour = firstNeighbour(columns, rows, row, column, covered);
        if (neighbour < 0) continue;
        const from = base + neighbour * 4;
        frames.copyWithin(base + cell * 4, from, from + COVERAGE);
      }
    }
  }
}

/**
 * Bilinearly upsample the binary cell mask, then box-blur it (separably) so
 * corridor edges and the gaps between routes become smooth rounded shapes.
 */
export function upsampleMask(
  mask: Uint8Array,
  columns: number,
  rows: number,
  factor: number,
): Uint8Array {
  const width = columns * factor;
  const height = rows * factor;
  const cell = (column: number, row: number) =>
    mask[
      Math.min(rows - 1, Math.max(0, row)) * columns + Math.min(columns - 1, Math.max(0, column))
    ] ?? 0;

  const fine = new Float32Array(width * height);
  for (let y = 0; y < height; y++) {
    const cy = (y + 0.5) / factor - 0.5;
    const row = Math.floor(cy);
    const ty = cy - row;
    for (let x = 0; x < width; x++) {
      const cx = (x + 0.5) / factor - 0.5;
      const column = Math.floor(cx);
      const tx = cx - column;
      const top = cell(column, row) * (1 - tx) + cell(column + 1, row) * tx;
      const bottom = cell(column, row + 1) * (1 - tx) + cell(column + 1, row + 1) * tx;
      fine[y * width + x] = top * (1 - ty) + bottom * ty;
    }
  }
  const radius = Math.max(1, Math.round(factor / 2));
  const blurred = boxBlur(boxBlur(fine, width, height, radius, true), width, height, radius, false);
  return Uint8Array.from(blurred, (value) => Math.round(value));
}

function boxBlur(
  source: Float32Array,
  width: number,
  height: number,
  radius: number,
  horizontal: boolean,
): Float32Array {
  const target = new Float32Array(source.length);
  const span = 2 * radius + 1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      let sum = 0;
      for (let offset = -radius; offset <= radius; offset++) {
        const sx = horizontal ? Math.min(width - 1, Math.max(0, x + offset)) : x;
        const sy = horizontal ? y : Math.min(height - 1, Math.max(0, y + offset));
        sum += source[sy * width + sx] ?? 0;
      }
      target[y * width + x] = sum / span;
    }
  }
  return target;
}
