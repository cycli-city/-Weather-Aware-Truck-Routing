/**
 * Monotone cubic refinement of the weather field before it reaches the GPU.
 *
 * Hardware bilinear filtering is only C0-continuous: its slope jumps at every
 * cell centre, which shows up as straight seams wherever a colour band crosses
 * a row or column of cells. Refining the field on the CPU with a separable
 * monotone cubic (PCHIP, Fritsch–Butland slopes) removes those seams while
 * keeping two properties a risk map needs:
 *
 * - it passes through the forecast values at cell centres, and
 * - it never overshoots: every refined value lies between neighbouring samples,
 *   so smoothing cannot invent a hazard (or hide one) that the data lacks.
 */

/** Precomputed Hermite weights for resampling a line of `length` samples. */
interface ResamplePlan {
  readonly length: number;
  readonly index: Int32Array; // left sample of each output
  readonly h00: Float32Array;
  readonly h10: Float32Array;
  readonly h01: Float32Array;
  readonly h11: Float32Array;
}

/**
 * Output texel j of an `n × factor` line sits at (j + 0.5) / factor in cell
 * units, i.e. at position (j + 0.5) / factor − 0.5 between sample centres, so
 * the refined texture covers exactly the extent of the original one. Outside
 * the first and last centres the line is held constant, like CLAMP_TO_EDGE.
 */
function resamplePlan(length: number, factor: number): ResamplePlan {
  const outputs = length * factor;
  const plan: ResamplePlan = {
    length,
    index: new Int32Array(outputs),
    h00: new Float32Array(outputs),
    h10: new Float32Array(outputs),
    h01: new Float32Array(outputs),
    h11: new Float32Array(outputs),
  };
  for (let j = 0; j < outputs; j++) {
    const position = Math.min(Math.max((j + 0.5) / factor - 0.5, 0), length - 1);
    const left = Math.min(Math.floor(position), Math.max(length - 2, 0));
    const t = length > 1 ? position - left : 0;
    plan.index[j] = left;
    plan.h00[j] = 2 * t ** 3 - 3 * t ** 2 + 1;
    plan.h10[j] = t ** 3 - 2 * t ** 2 + t;
    plan.h01[j] = -2 * t ** 3 + 3 * t ** 2;
    plan.h11[j] = t ** 3 - t ** 2;
  }
  return plan;
}

/**
 * Fritsch–Butland slopes for unit-spaced samples: zero at local extrema, else
 * the harmonic mean of the neighbouring secants, which bounds each slope by
 * twice the smaller secant and so guarantees a monotone (overshoot-free) cubic.
 */
export function monotoneSlopes(values: Float32Array, length: number, slopes: Float32Array): void {
  if (length < 2) {
    slopes[0] = 0;
    return;
  }
  let previous = (values[1] ?? 0) - (values[0] ?? 0);
  slopes[0] = previous;
  for (let i = 1; i < length - 1; i++) {
    const next = (values[i + 1] ?? 0) - (values[i] ?? 0);
    slopes[i] = previous * next > 0 ? (2 * previous * next) / (previous + next) : 0;
    previous = next;
  }
  slopes[length - 1] = previous;
}

function resampleLine(
  values: Float32Array,
  slopes: Float32Array,
  plan: ResamplePlan,
  output: Float32Array,
): void {
  if (plan.length === 1) {
    output.fill(values[0] ?? 0, 0, plan.index.length);
    return;
  }
  monotoneSlopes(values, plan.length, slopes);
  for (let j = 0; j < plan.index.length; j++) {
    const i = plan.index[j] ?? 0;
    output[j] =
      (plan.h00[j] ?? 0) * (values[i] ?? 0) +
      (plan.h10[j] ?? 0) * (slopes[i] ?? 0) +
      (plan.h01[j] ?? 0) * (values[i + 1] ?? 0) +
      (plan.h11[j] ?? 0) * (slopes[i + 1] ?? 0);
  }
}

/**
 * Refine interleaved RGBA byte layers (`layers × rows × columns × 4`, rows
 * north→south) by `factor` along both axes, one channel at a time.
 */
export function upsampleLayers(
  source: Uint8Array,
  columns: number,
  rows: number,
  layers: number,
  factor: number,
): Uint8Array {
  if (factor === 1) return source.slice();
  const width = columns * factor;
  const height = rows * factor;
  const target = new Uint8Array(width * height * layers * 4);
  const across = resamplePlan(columns, factor);
  const down = resamplePlan(rows, factor);
  const longest = Math.max(width, height);
  const line = new Float32Array(longest);
  const slopes = new Float32Array(longest);
  const refined = new Float32Array(longest);
  const rowPass = new Float32Array(width * rows);

  for (let layer = 0; layer < layers; layer++) {
    const sourceLayer = layer * rows * columns * 4;
    const targetLayer = layer * height * width * 4;
    for (let channel = 0; channel < 4; channel++) {
      for (let row = 0; row < rows; row++) {
        for (let column = 0; column < columns; column++) {
          line[column] = source[sourceLayer + (row * columns + column) * 4 + channel] ?? 0;
        }
        resampleLine(line, slopes, across, refined);
        rowPass.set(refined.subarray(0, width), row * width);
      }
      for (let x = 0; x < width; x++) {
        for (let row = 0; row < rows; row++) line[row] = rowPass[row * width + x] ?? 0;
        resampleLine(line, slopes, down, refined);
        for (let y = 0; y < height; y++) {
          // Monotone values stay within 0–255; the clamp only absorbs rounding.
          target[targetLayer + (y * width + x) * 4 + channel] = Math.min(
            255,
            Math.max(0, Math.round(refined[y] ?? 0)),
          );
        }
      }
    }
  }
  return target;
}

/** The largest refinement (up to 4×) that keeps a layer within `maxTexels`. */
export function refinementFactor(columns: number, rows: number, maxTexels = 65_536): number {
  return Math.max(1, Math.min(4, Math.floor(Math.sqrt(maxTexels / (columns * rows)))));
}
