import type {
  ExpressionSpecification,
  GeoJSONSource,
  LineLayerSpecification,
  MapLayerMouseEvent,
  Map as MapLibreMap,
} from "maplibre-gl";
import { useEffect, useMemo } from "react";

import { usePrefersReducedMotion } from "../../lib/hooks";
import { isStackedLayout } from "../../lib/layout";
import { buildMotion, type RouteMotion } from "../../lib/motion";
import { RISK_STYLES, UNKNOWN_RISK_COLOR } from "../../lib/risk";
import { findRoute, usePlannerStore, useSelectedRoute } from "../../state/store";
import { checkpointPoints, planBounds, riskSegments, routeLines } from "./geojson";
import { firstSymbolLayerId } from "./basemap";
import { useMap } from "./mapContext";

const SOURCE = { routes: "routes", risk: "route-risk", checkpoints: "checkpoints" } as const;
const LAYER = {
  altCasing: "routes-alt-casing",
  alt: "routes-alt",
  selectedCasing: "route-selected-casing",
  risk: "route-risk",
  hit: "routes-hit",
  checkpoints: "checkpoints",
} as const;
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
/** Room around framed routes; on wide layouts, clear of the floating forecast bar. */
const FIT_PADDING = { top: 72, right: 72, bottom: 190, left: 72 };
const STACKED_FIT_PADDING = { top: 36, right: 36, bottom: 36, left: 36 };

/** Colour by the feature's `level` property, from the shared risk palette. */
const LEVEL_COLOR: ExpressionSpecification = [
  "match",
  ["get", "level"],
  "low",
  RISK_STYLES.low.color,
  "moderate",
  RISK_STYLES.moderate.color,
  "high",
  RISK_STYLES.high.color,
  "severe",
  RISK_STYLES.severe.color,
  "no_travel",
  RISK_STYLES.no_travel.color,
  UNKNOWN_RISK_COLOR,
];
const HOVERED: ExpressionSpecification = ["boolean", ["feature-state", "hover"], false];
const HIGHLIGHTED: ExpressionSpecification = ["boolean", ["feature-state", "highlight"], false];
const ROUND: NonNullable<LineLayerSpecification["layout"]> = {
  "line-join": "round",
  "line-cap": "round",
};

/** Replace a GeoJSON source's data; parsing happens in a worker and failures are reported. */
function setSourceData(map: MapLibreMap, sourceId: string, data: GeoJSON.FeatureCollection): void {
  map
    .getSource<GeoJSONSource>(sourceId)
    ?.setData(data)
    .catch((error: unknown) => {
      console.error(`Could not update map source "${sourceId}"`, error);
    });
}

/** Route lines, the selected route's risk colouring, and its checkpoints. */
export function RouteLayers() {
  const map = useMap();
  const plan = usePlannerStore((state) => state.plan);
  const selected = useSelectedRoute();
  const hoveredRouteId = usePlannerStore((state) => state.hoveredRouteId);
  const hoveredCheckpoint = usePlannerStore((state) => state.hoveredCheckpoint);
  const activeCheckpoint = usePlannerStore((state) => state.activeCheckpoint);
  const reducedMotion = usePrefersReducedMotion();
  const motions = useMemo(
    () => new Map<string, RouteMotion>(plan?.routes.map((route) => [route.id, buildMotion(route)])),
    [plan],
  );

  // Sources and layers are created once; later effects only swap their data.
  useEffect(() => {
    map.addSource(SOURCE.routes, { type: "geojson", data: EMPTY, promoteId: "id" });
    map.addSource(SOURCE.risk, { type: "geojson", data: EMPTY });
    map.addSource(SOURCE.checkpoints, { type: "geojson", data: EMPTY });
    // Lines go beneath the basemap's labels (place names stay readable);
    // the interactive checkpoints and hit area go on top of everything.
    const beneathLabels = firstSymbolLayerId(map.getStyle());
    map.addLayer(
      {
        id: LAYER.altCasing,
        type: "line",
        source: SOURCE.routes,
        layout: ROUND,
        paint: {
          "line-color": "#ffffff",
          "line-width": ["case", HOVERED, 9, 7],
          "line-opacity": 0.9,
        },
      },
      beneathLabels,
    );
    map.addLayer(
      {
        id: LAYER.alt,
        type: "line",
        source: SOURCE.routes,
        layout: ROUND,
        paint: {
          "line-color": ["case", HOVERED, "#1e293b", "#5b6b80"],
          "line-width": ["case", HOVERED, 5.5, 4],
          "line-opacity": ["case", HOVERED, 0.95, 0.75],
        },
      },
      beneathLabels,
    );
    map.addLayer(
      {
        id: LAYER.selectedCasing,
        type: "line",
        source: SOURCE.routes,
        layout: ROUND,
        paint: { "line-color": "#ffffff", "line-width": 11 },
      },
      beneathLabels,
    );
    map.addLayer(
      {
        id: LAYER.risk,
        type: "line",
        source: SOURCE.risk,
        layout: ROUND,
        paint: { "line-color": LEVEL_COLOR, "line-width": 6 },
      },
      beneathLabels,
    );
    map.addLayer({
      id: LAYER.hit,
      type: "line",
      source: SOURCE.routes,
      paint: { "line-color": "#000000", "line-opacity": 0, "line-width": 22 },
    });
    map.addLayer({
      id: LAYER.checkpoints,
      type: "circle",
      source: SOURCE.checkpoints,
      paint: {
        "circle-color": LEVEL_COLOR,
        // Zoom must drive a top-level interpolation; highlighting varies each stop.
        "circle-radius": [
          "interpolate",
          ["linear"],
          ["zoom"],
          4,
          ["case", HIGHLIGHTED, 7, 3.5],
          9,
          ["case", HIGHLIGHTED, 9, 6],
        ],
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": ["case", HIGHLIGHTED, 3, 1.5],
      },
    });
    return () => {
      for (const id of Object.values(LAYER).reverse()) if (map.getLayer(id)) map.removeLayer(id);
      for (const id of Object.values(SOURCE)) if (map.getSource(id)) map.removeSource(id);
    };
  }, [map]);

  // Data and selection.
  useEffect(() => {
    const selectedId = selected?.id ?? "";
    const motion = selected ? motions.get(selected.id) : undefined;
    setSourceData(map, SOURCE.routes, plan ? routeLines(plan, motions) : EMPTY);
    setSourceData(map, SOURCE.risk, selected && motion ? riskSegments(selected, motion) : EMPTY);
    setSourceData(map, SOURCE.checkpoints, selected ? checkpointPoints(selected) : EMPTY);
    const isSelected: ExpressionSpecification = ["==", ["get", "id"], selectedId];
    map.setFilter(LAYER.altCasing, ["!", isSelected]);
    map.setFilter(LAYER.alt, ["!", isSelected]);
    map.setFilter(LAYER.selectedCasing, isSelected);
  }, [map, plan, motions, selected]);

  // Store → map: hover and highlight states.
  useEffect(() => {
    if (!hoveredRouteId) return;
    const target = { source: SOURCE.routes, id: hoveredRouteId };
    map.setFeatureState(target, { hover: true });
    return () => {
      // Cleanups run in declaration order, so the source may already be gone.
      if (map.getSource(SOURCE.routes)) map.setFeatureState(target, { hover: false });
    };
  }, [map, hoveredRouteId, plan]);

  useEffect(() => {
    const ref = hoveredCheckpoint ?? activeCheckpoint;
    if (!ref || ref.routeId !== selected?.id) return;
    const target = { source: SOURCE.checkpoints, id: ref.index };
    map.setFeatureState(target, { highlight: true });
    return () => {
      if (map.getSource(SOURCE.checkpoints)) map.setFeatureState(target, { highlight: false });
    };
  }, [map, hoveredCheckpoint, activeCheckpoint, selected]);

  // Map → store: pointer interactions.
  useEffect(() => {
    const store = usePlannerStore.getState;
    const canvas = map.getCanvas();
    const routeId = (event: MapLayerMouseEvent) => {
      const id: unknown = event.features?.[0]?.properties.id;
      return typeof id === "string" ? id : null;
    };
    const checkpointIndex = (event: MapLayerMouseEvent) => {
      const index: unknown = event.features?.[0]?.properties.index;
      return typeof index === "number" ? index : null;
    };
    const onRouteMove = (event: MapLayerMouseEvent) => {
      canvas.style.cursor = "pointer";
      store().hoverRoute(routeId(event));
    };
    const onRouteLeave = () => {
      canvas.style.cursor = "";
      store().hoverRoute(null);
    };
    const onRouteClick = (event: MapLayerMouseEvent) => {
      const onCheckpoint = map.queryRenderedFeatures(event.point, { layers: [LAYER.checkpoints] });
      const id = routeId(event);
      if (onCheckpoint.length === 0 && id) store().selectRoute(id);
    };
    const onCheckpointMove = (event: MapLayerMouseEvent) => {
      const index = checkpointIndex(event);
      const { selectedRouteId } = store();
      canvas.style.cursor = "pointer";
      if (index !== null && selectedRouteId)
        store().hoverCheckpoint({ routeId: selectedRouteId, index });
    };
    const onCheckpointLeave = () => store().hoverCheckpoint(null);
    const onCheckpointClick = (event: MapLayerMouseEvent) => {
      const index = checkpointIndex(event);
      const { selectedRouteId } = store();
      if (index !== null && selectedRouteId)
        store().activateCheckpoint({ routeId: selectedRouteId, index });
    };

    map.on("mousemove", LAYER.hit, onRouteMove);
    map.on("mouseleave", LAYER.hit, onRouteLeave);
    map.on("click", LAYER.hit, onRouteClick);
    map.on("mousemove", LAYER.checkpoints, onCheckpointMove);
    map.on("mouseleave", LAYER.checkpoints, onCheckpointLeave);
    map.on("click", LAYER.checkpoints, onCheckpointClick);
    return () => {
      map.off("mousemove", LAYER.hit, onRouteMove);
      map.off("mouseleave", LAYER.hit, onRouteLeave);
      map.off("click", LAYER.hit, onRouteClick);
      map.off("mousemove", LAYER.checkpoints, onCheckpointMove);
      map.off("mouseleave", LAYER.checkpoints, onCheckpointLeave);
      map.off("click", LAYER.checkpoints, onCheckpointClick);
    };
  }, [map]);

  // Frame a new plan.
  useEffect(() => {
    const bounds = planBounds(motions);
    if (!bounds) return;
    const padding = isStackedLayout() ? STACKED_FIT_PADDING : FIT_PADDING;
    map.fitBounds(bounds, { padding, duration: reducedMotion ? 0 : 900 });
  }, [map, motions, reducedMotion]);

  // Bring an activated checkpoint into view.
  useEffect(() => {
    if (!activeCheckpoint) return;
    const checkpoint = findRoute(usePlannerStore.getState().plan, activeCheckpoint.routeId)
      ?.checkpoints[activeCheckpoint.index];
    if (!checkpoint) return;
    const lngLat: [number, number] = [checkpoint.lon, checkpoint.lat];
    if (!map.getBounds().contains(lngLat)) {
      map.easeTo({ center: lngLat, duration: reducedMotion ? 0 : 600 });
    }
  }, [map, activeCheckpoint, reducedMotion]);

  return null;
}
