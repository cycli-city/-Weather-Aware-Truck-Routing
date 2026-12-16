import { create } from "zustand";
import { subscribeWithSelector } from "zustand/middleware";

import type { PlanResponse, Route } from "../api/types";
import type { HeatmapMode } from "../features/heatmap/ramps";

export const FORECAST_HOURS = 48;

export interface CheckpointRef {
  readonly routeId: string;
  readonly index: number;
}

interface PlannerState {
  plan: PlanResponse | null;
  selectedRouteId: string | null;
  hoveredRouteId: string | null;
  hoveredCheckpoint: CheckpointRef | null;
  activeCheckpoint: CheckpointRef | null;
  /** Hours since departure shown by the map (0–48, fractional). */
  forecastHour: number;
  playing: boolean;
  heatmapMode: HeatmapMode;
  heatmapVisible: boolean;

  showPlan: (plan: PlanResponse) => void;
  clearPlan: () => void;
  selectRoute: (routeId: string) => void;
  hoverRoute: (routeId: string | null) => void;
  hoverCheckpoint: (ref: CheckpointRef | null) => void;
  activateCheckpoint: (ref: CheckpointRef | null) => void;
  setForecastHour: (hour: number) => void;
  setPlaying: (playing: boolean) => void;
  setHeatmapMode: (mode: HeatmapMode) => void;
  setHeatmapVisible: (visible: boolean) => void;
}

const clampHour = (hour: number) => Math.min(FORECAST_HOURS, Math.max(0, hour));

/**
 * UI state shared by the panels and the map. High-frequency values (the
 * forecast hour while scrubbing or playing) are read imperatively by map
 * layers through `subscribe`, so they never re-render the React tree.
 */
export const usePlannerStore = create<PlannerState>()(
  subscribeWithSelector((set, get) => ({
    plan: null,
    selectedRouteId: null,
    hoveredRouteId: null,
    hoveredCheckpoint: null,
    activeCheckpoint: null,
    forecastHour: 0,
    playing: false,
    heatmapMode: "risk",
    heatmapVisible: true,

    showPlan: (plan) =>
      set({
        plan,
        selectedRouteId: plan.recommendation.route_id,
        hoveredRouteId: null,
        hoveredCheckpoint: null,
        activeCheckpoint: null,
        forecastHour: 0,
        playing: false,
      }),
    clearPlan: () =>
      set({ plan: null, selectedRouteId: null, activeCheckpoint: null, playing: false }),
    selectRoute: (routeId) => set({ selectedRouteId: routeId, activeCheckpoint: null }),
    hoverRoute: (routeId) => set({ hoveredRouteId: routeId }),
    hoverCheckpoint: (ref) => set({ hoveredCheckpoint: ref }),
    activateCheckpoint: (ref) => {
      if (!ref) {
        set({ activeCheckpoint: null });
        return;
      }
      const checkpoint = findRoute(get().plan, ref.routeId)?.checkpoints[ref.index];
      set({
        activeCheckpoint: ref,
        selectedRouteId: ref.routeId,
        playing: false,
        ...(checkpoint ? { forecastHour: clampHour(checkpoint.elapsed_s / 3600) } : {}),
      });
    },
    setForecastHour: (hour) => set({ forecastHour: clampHour(hour) }),
    setPlaying: (playing) => set({ playing }),
    setHeatmapMode: (heatmapMode) => set({ heatmapMode, heatmapVisible: true }),
    setHeatmapVisible: (heatmapVisible) => set({ heatmapVisible }),
  })),
);

export function findRoute(plan: PlanResponse | null, routeId: string | null): Route | undefined {
  return plan?.routes.find((route) => route.id === routeId);
}

/** The currently selected route (falls back to the recommendation). */
export function useSelectedRoute(): Route | undefined {
  return usePlannerStore((state) =>
    findRoute(state.plan, state.selectedRouteId ?? state.plan?.recommendation.route_id ?? null),
  );
}
