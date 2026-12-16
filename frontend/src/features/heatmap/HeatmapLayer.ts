import { MercatorCoordinate } from "maplibre-gl";
import type {
  CustomLayerInterface,
  CustomRenderMethodInput,
  Map as MapLibreMap,
} from "maplibre-gl";

import { LOOKUP_WIDTH, type HeatmapGrid } from "./decode";
import { MODE_INDEX, RAMP_ROWS, RAMP_WIDTH, type HeatmapMode } from "./ramps";
import { FRAGMENT_SHADER, VERTEX_SHADER } from "./shaders";

const UNIFORMS = [
  "u_matrix",
  "u_frames",
  "u_mask",
  "u_riskLookup",
  "u_ramps",
  "u_riskColors",
  "u_frameA",
  "u_frameB",
  "u_blend",
  "u_mode",
  "u_opacity",
] as const;
type UniformName = (typeof UNIFORMS)[number];

interface GpuResources {
  readonly program: WebGLProgram;
  readonly uniforms: Readonly<Record<UniformName, WebGLUniformLocation | null>>;
  readonly vao: WebGLVertexArrayObject;
  readonly quad: WebGLBuffer;
  readonly frames: WebGLTexture;
  readonly mask: WebGLTexture;
  readonly riskLookup: WebGLTexture;
  readonly ramps: WebGLTexture;
}

/**
 * A MapLibre custom layer that draws the corridor weather field with WebGL2.
 *
 * MapLibre caches GL state and only resynchronises it after a custom layer's
 * `render`, so this layer touches GL *only* inside `render`: resources are
 * created there on first use and data uploads are deferred to the next frame.
 * Setters therefore just record state and request a repaint, which also makes
 * them cheap enough to call on every slider movement.
 */
export class CorridorHeatmapLayer implements CustomLayerInterface {
  readonly id: string;
  readonly type = "custom" as const;
  readonly renderingMode = "2d" as const;

  private map: MapLibreMap | null = null;
  private gpu: GpuResources | null = null;
  private grid: HeatmapGrid | null = null;
  private ramp: Uint8Array | null = null;
  private riskColors: Float32Array;
  private gridDirty = false;
  private rampDirty = false;
  private frame = 0;
  private mode: HeatmapMode = "risk";
  private opacity = 0.85;
  private readonly matrix = new Float32Array(16);

  constructor(id: string, riskColors: Float32Array) {
    this.id = id;
    this.riskColors = riskColors;
  }

  // -- public API (no GL calls here) -----------------------------------------
  setGrid(grid: HeatmapGrid | null): void {
    this.grid = grid;
    this.gridDirty = grid !== null;
    this.repaint();
  }

  setRamp(ramp: Uint8Array): void {
    this.ramp = ramp;
    this.rampDirty = true;
    this.repaint();
  }

  /** Fractional frame index: 2.25 blends frames 2 and 3 at 25%. */
  setFrame(frame: number): void {
    if (frame !== this.frame) {
      this.frame = frame;
      this.repaint();
    }
  }

  setMode(mode: HeatmapMode): void {
    this.mode = mode;
    this.repaint();
  }

  setOpacity(opacity: number): void {
    this.opacity = opacity;
    this.repaint();
  }

  // -- CustomLayerInterface ----------------------------------------------------
  onAdd(map: MapLibreMap): void {
    this.map = map;
  }

  onRemove(_map: MapLibreMap, gl: WebGL2RenderingContext): void {
    if (this.gpu) {
      gl.deleteProgram(this.gpu.program);
      gl.deleteVertexArray(this.gpu.vao);
      gl.deleteBuffer(this.gpu.quad);
      gl.deleteTexture(this.gpu.frames);
      gl.deleteTexture(this.gpu.mask);
      gl.deleteTexture(this.gpu.riskLookup);
      gl.deleteTexture(this.gpu.ramps);
    }
    this.gpu = null;
    this.map = null;
  }

  render(gl: WebGL2RenderingContext, options: CustomRenderMethodInput): void {
    if (!this.grid || !this.ramp) return;
    const gpu = (this.gpu ??= createResources(gl));
    if (this.gridDirty) {
      uploadGrid(gl, gpu, this.grid);
      this.gridDirty = false;
    }
    if (this.rampDirty) {
      uploadRamp(gl, gpu, this.ramp);
      this.rampDirty = false;
    }

    const lastFrame = this.grid.frameCount - 1;
    const frame = Math.min(Math.max(this.frame, 0), lastFrame);
    const frameA = Math.floor(frame);
    this.matrix.set(options.defaultProjectionData.mainMatrix);

    gl.useProgram(gpu.program);
    gl.bindVertexArray(gpu.vao);
    gl.uniformMatrix4fv(gpu.uniforms.u_matrix, false, this.matrix);
    gl.uniform4fv(gpu.uniforms.u_riskColors, this.riskColors);
    gl.uniform1f(gpu.uniforms.u_frameA, frameA);
    gl.uniform1f(gpu.uniforms.u_frameB, Math.min(frameA + 1, lastFrame));
    gl.uniform1f(gpu.uniforms.u_blend, frame - frameA);
    gl.uniform1i(gpu.uniforms.u_mode, MODE_INDEX[this.mode]);
    gl.uniform1f(gpu.uniforms.u_opacity, this.opacity);
    bindTexture(gl, gpu.uniforms.u_frames, 0, gl.TEXTURE_2D_ARRAY, gpu.frames);
    bindTexture(gl, gpu.uniforms.u_mask, 1, gl.TEXTURE_2D, gpu.mask);
    bindTexture(gl, gpu.uniforms.u_riskLookup, 2, gl.TEXTURE_2D, gpu.riskLookup);
    bindTexture(gl, gpu.uniforms.u_ramps, 3, gl.TEXTURE_2D, gpu.ramps);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.bindVertexArray(null);
  }

  private repaint(): void {
    this.map?.triggerRepaint();
  }
}

// ---------------------------------------------------------------------------
// GL helpers
// ---------------------------------------------------------------------------
function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type);
  if (!shader) throw new Error("Unable to create a WebGL shader.");
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader) ?? "unknown error";
    gl.deleteShader(shader);
    throw new Error(`Heatmap shader failed to compile: ${log}`);
  }
  return shader;
}

function createResources(gl: WebGL2RenderingContext): GpuResources {
  const program = gl.createProgram();
  const vertex = compile(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
  const fragment = compile(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  gl.deleteShader(vertex);
  gl.deleteShader(fragment);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    throw new Error(`Heatmap program failed to link: ${gl.getProgramInfoLog(program) ?? ""}`);
  }
  const uniforms = Object.fromEntries(
    UNIFORMS.map((name) => [name, gl.getUniformLocation(program, name)]),
  ) as Record<UniformName, WebGLUniformLocation | null>;

  const vao = gl.createVertexArray();
  const quad = gl.createBuffer();
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  const stride = 4 * Float32Array.BYTES_PER_ELEMENT;
  const position = gl.getAttribLocation(program, "a_position");
  const uv = gl.getAttribLocation(program, "a_uv");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, stride, 0);
  gl.enableVertexAttribArray(uv);
  gl.vertexAttribPointer(uv, 2, gl.FLOAT, false, stride, 2 * Float32Array.BYTES_PER_ELEMENT);
  gl.bindVertexArray(null);

  return {
    program,
    uniforms,
    vao,
    quad,
    frames: createTexture(gl, gl.TEXTURE_2D_ARRAY, gl.LINEAR),
    mask: createTexture(gl, gl.TEXTURE_2D, gl.LINEAR),
    riskLookup: createTexture(gl, gl.TEXTURE_2D, gl.LINEAR),
    ramps: createTexture(gl, gl.TEXTURE_2D, gl.LINEAR),
  };
}

function createTexture(gl: WebGL2RenderingContext, target: number, filter: number): WebGLTexture {
  const texture = gl.createTexture();
  gl.bindTexture(target, texture);
  gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, filter);
  gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, filter);
  gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  return texture;
}

function setUnpackState(gl: WebGL2RenderingContext): void {
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
}

function uploadGrid(gl: WebGL2RenderingContext, gpu: GpuResources, grid: HeatmapGrid): void {
  setUnpackState(gl);
  gl.bindTexture(gl.TEXTURE_2D_ARRAY, gpu.frames);
  gl.texImage3D(
    gl.TEXTURE_2D_ARRAY, 0, gl.RGBA8, grid.fieldWidth, grid.fieldHeight, grid.frameCount, 0,
    gl.RGBA, gl.UNSIGNED_BYTE, grid.frames,
  ); // prettier-ignore
  gl.bindTexture(gl.TEXTURE_2D, gpu.mask);
  gl.texImage2D(
    gl.TEXTURE_2D, 0, gl.R8, grid.maskWidth, grid.maskHeight, 0, gl.RED, gl.UNSIGNED_BYTE, grid.mask,
  ); // prettier-ignore
  gl.bindTexture(gl.TEXTURE_2D, gpu.riskLookup);
  gl.texImage2D(
    gl.TEXTURE_2D, 0, gl.R8, LOOKUP_WIDTH, 3, 0, gl.RED, gl.UNSIGNED_BYTE, grid.riskLookup,
  ); // prettier-ignore

  // The quad spans the grid's outer cell edges; uv (0, 0) is the north-west corner.
  const { west, south, east, north } = grid.bounds;
  const nw = MercatorCoordinate.fromLngLat([west, north]);
  const se = MercatorCoordinate.fromLngLat([east, south]);
  gl.bindBuffer(gl.ARRAY_BUFFER, gpu.quad);
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([nw.x, nw.y, 0, 0, se.x, nw.y, 1, 0, nw.x, se.y, 0, 1, se.x, se.y, 1, 1]),
    gl.STATIC_DRAW,
  );
}

function uploadRamp(gl: WebGL2RenderingContext, gpu: GpuResources, ramp: Uint8Array): void {
  setUnpackState(gl);
  gl.bindTexture(gl.TEXTURE_2D, gpu.ramps);
  gl.texImage2D(
    gl.TEXTURE_2D, 0, gl.RGBA8, RAMP_WIDTH, RAMP_ROWS, 0, gl.RGBA, gl.UNSIGNED_BYTE, ramp,
  ); // prettier-ignore
}

function bindTexture(
  gl: WebGL2RenderingContext,
  location: WebGLUniformLocation | null,
  unit: number,
  target: number,
  texture: WebGLTexture,
): void {
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(target, texture);
  gl.uniform1i(location, unit);
}
