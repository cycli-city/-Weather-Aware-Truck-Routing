import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { planFixture } from "../test/fixtures";
import { resetStore } from "../test/render";
import { FORECAST_HOURS, usePlannerStore } from "./store";

const store = () => usePlannerStore.getState();

beforeEach(() => {
  store().showPlan(planFixture);
});

afterEach(() => {
  resetStore();
});

describe("planner store", () => {
  it("shows a new plan from departure, with the recommendation selected", () => {
    store().setForecastHour(12);
    store().setPlaying(true);
    store().selectRoute("A");

    store().showPlan(planFixture);

    expect(store()).toMatchObject({
      selectedRouteId: planFixture.recommendation.route_id,
      forecastHour: 0,
      playing: false,
      activeCheckpoint: null,
    });
  });

  it("clamps the forecast hour to the 0–48 h window", () => {
    store().setForecastHour(-3);
    expect(store().forecastHour).toBe(0);
    store().setForecastHour(60);
    expect(store().forecastHour).toBe(FORECAST_HOURS);
  });

  it("activating a checkpoint selects its route and jumps to the truck's arrival there", () => {
    const route = planFixture.routes[0]!;
    const checkpoint = route.checkpoints[4]!;
    store().setPlaying(true);

    store().activateCheckpoint({ routeId: route.id, index: 4 });

    expect(store().selectedRouteId).toBe(route.id);
    expect(store().forecastHour).toBeCloseTo(checkpoint.elapsed_s / 3600);
    expect(store().playing).toBe(false);

    store().activateCheckpoint(null);
    expect(store().activeCheckpoint).toBeNull();
    expect(store().selectedRouteId).toBe(route.id);
  });

  it("choosing a heatmap layer also shows the heatmap", () => {
    store().setHeatmapVisible(false);
    store().setHeatmapMode("snow");
    expect(store()).toMatchObject({ heatmapMode: "snow", heatmapVisible: true });
  });

  it("clears the plan", () => {
    store().clearPlan();
    expect(store()).toMatchObject({ plan: null, selectedRouteId: null, playing: false });
  });
});
