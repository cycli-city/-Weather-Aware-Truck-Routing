import { useEffect, useMemo } from "react";

import { useCorridorForecast, useRules } from "../../api/queries";
import { usePlannerStore } from "../../state/store";
import { firstSymbolLayerId } from "../map/basemap";
import { useMap } from "../map/mapContext";
import { CorridorHeatmapLayer } from "./HeatmapLayer";
import { buildRampTexture, riskColorUniform } from "./ramps";

const LAYER_ID = "corridor-heatmap";
const MS_PER_HOUR = 3_600_000;

/** Feeds the WebGL heatmap layer: data, colour ramps, mode, visibility and time. */
export function HeatmapController() {
  const map = useMap();
  const plan = usePlannerStore((state) => state.plan);
  const mode = usePlannerStore((state) => state.heatmapMode);
  const visible = usePlannerStore((state) => state.heatmapVisible);
  const rules = useRules();
  const forecast = useCorridorForecast(plan);
  const grid = forecast.data ?? null;
  const layer = useMemo(() => new CorridorHeatmapLayer(LAYER_ID, riskColorUniform()), []);

  useEffect(() => {
    // Beneath the basemap's labels, so place names stay readable over the weather.
    map.addLayer(layer, firstSymbolLayerId(map.getStyle()));
    return () => {
      if (map.getLayer(LAYER_ID)) map.removeLayer(LAYER_ID);
    };
  }, [map, layer]);

  useEffect(() => {
    layer.setGrid(grid);
  }, [layer, grid]);

  useEffect(() => {
    if (rules.data && grid) layer.setRamp(buildRampTexture(rules.data, grid.scales));
  }, [layer, rules.data, grid]);

  useEffect(() => {
    layer.setMode(mode);
  }, [layer, mode]);

  useEffect(() => {
    map.setLayoutProperty(LAYER_ID, "visibility", visible ? "visible" : "none");
  }, [map, visible]);

  // Slider → frame, imperatively (no React render per frame). Frame 0 is the
  // top of the departure hour, so hour h maps to a fractional frame index.
  useEffect(() => {
    if (!grid || !plan) return;
    const departureMs = Date.parse(plan.inputs.departure_time);
    const show = (hour: number) =>
      layer.setFrame((departureMs + hour * MS_PER_HOUR - grid.startMs) / grid.stepMs);
    show(usePlannerStore.getState().forecastHour);
    return usePlannerStore.subscribe((state) => state.forecastHour, show);
  }, [layer, grid, plan]);

  return null;
}
