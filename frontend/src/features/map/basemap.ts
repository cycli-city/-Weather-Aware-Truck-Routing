import type { StyleSpecification } from "maplibre-gl";

/** Free, key-less vector tiles (OpenStreetMap data) in a calm, light style. */
export const BASEMAP_STYLE_URL = "https://tiles.openfreemap.org/styles/positron";

/** Used when the tile service is unreachable: the app keeps working without a basemap. */
export const FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": "#e9eef3" } }],
};

export async function loadBasemapStyle(
  url = BASEMAP_STYLE_URL,
  timeoutMs = 8000,
): Promise<{ style: StyleSpecification | string; fallback: boolean }> {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return { style: (await response.json()) as StyleSpecification, fallback: false };
  } catch {
    return { style: FALLBACK_STYLE, fallback: true };
  }
}

/** Id of the first label layer, so data layers can be drawn beneath the labels. */
export function firstSymbolLayerId(style: StyleSpecification | undefined): string | undefined {
  return style?.layers.find((layer) => layer.type === "symbol")?.id;
}
