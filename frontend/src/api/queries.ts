import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";

import { decodeCorridorForecast, type HeatmapGrid } from "../features/heatmap/decode";
import { usePlannerStore } from "../state/store";
import { api, type ApiError } from "./client";
import type { PlanRequest, PlanResponse } from "./types";

const MINUTE = 60_000;

/** Risk thresholds and priorities; fixed for the lifetime of the page. */
export function useRules() {
  return useQuery({
    queryKey: ["rules"],
    queryFn: ({ signal }) => api.rules(signal),
    staleTime: Infinity,
  });
}

export function usePlaceSearch(query: string) {
  const trimmed = query.trim();
  return useQuery({
    queryKey: ["geocode", trimmed.toLowerCase()],
    queryFn: ({ signal }) => api.geocode(trimmed, signal),
    enabled: trimmed.length >= 2,
    staleTime: 60 * MINUTE,
    placeholderData: keepPreviousData,
  });
}

export function usePlanTrip() {
  const showPlan = usePlannerStore((state) => state.showPlan);
  return useMutation<PlanResponse, ApiError, PlanRequest>({
    mutationFn: (request) => api.plan(request),
    onSuccess: showPlan,
  });
}

/** The corridor heatmap for a plan, decoded into GPU-ready textures. */
export function useCorridorForecast(plan: PlanResponse | null) {
  return useQuery<HeatmapGrid, ApiError>({
    queryKey: ["corridor-forecast", plan?.plan_id],
    queryFn: async ({ signal }) => {
      if (!plan) throw new Error("No plan to forecast.");
      const payload = await api.corridorForecast(
        {
          routes: plan.routes.map((route) => route.path.polyline6),
          start_time: plan.inputs.departure_time,
          load_weight_lb: plan.inputs.load_weight_lb,
        },
        signal,
      );
      return decodeCorridorForecast(payload);
    },
    enabled: plan !== null,
    staleTime: 30 * MINUTE,
    retry: 1,
  });
}
