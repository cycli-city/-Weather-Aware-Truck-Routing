import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePlannerStore } from "../../state/store";
import { corridorFixture, planFixture } from "../../test/fixtures";
import { apiError, renderWithQueries, resetStore, stubApi } from "../../test/render";
import { ForecastBar } from "./ForecastBar";

const store = () => usePlannerStore.getState();
const slider = () => screen.getByRole("slider", { name: "Forecast hour after departure" });

beforeEach(() => {
  stubApi({ "/api/v1/corridor-forecast": () => corridorFixture });
  store().showPlan(planFixture);
});

afterEach(() => {
  resetStore();
  vi.restoreAllMocks();
});

describe("ForecastBar", () => {
  it("renders nothing without a plan", () => {
    store().clearPlan();
    const { container } = renderWithQueries(<ForecastBar />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the departure time and offset for the slider position", () => {
    renderWithQueries(<ForecastBar />);
    expect(screen.getByText("Departure")).toBeVisible();

    fireEvent.change(slider(), { target: { value: "6.5" } });
    expect(store().forecastHour).toBe(6.5);
    expect(screen.getByText("+6h 30m after departure")).toBeVisible();
  });

  it("steps whole hours with the arrow keys, six with Shift", async () => {
    renderWithQueries(<ForecastBar />);
    store().setForecastHour(2.25);
    slider().focus();

    await userEvent.keyboard("{ArrowRight}");
    expect(store().forecastHour).toBe(3); // snaps to the next whole hour
    await userEvent.keyboard("{Shift>}{ArrowRight}{/Shift}");
    expect(store().forecastHour).toBe(9);
    await userEvent.keyboard("{ArrowLeft}");
    expect(store().forecastHour).toBe(8);
    await userEvent.keyboard(" ");
    expect(store().playing).toBe(true);
  });

  it("switches heatmap layers and visibility", async () => {
    renderWithQueries(<ForecastBar />);

    await userEvent.click(
      within(screen.getByRole("group", { name: "Heatmap layer" })).getByLabelText("Wind"),
    );
    expect(store().heatmapMode).toBe("wind");

    await userEvent.click(screen.getByRole("button", { name: "Hide weather heatmap" }));
    expect(store().heatmapVisible).toBe(false);
    expect(screen.getByRole("button", { name: "Show weather heatmap" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("toggles playback from the play button", async () => {
    renderWithQueries(<ForecastBar />);
    await userEvent.click(screen.getByRole("button", { name: "Play forecast" }));
    expect(store().playing).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Pause forecast playback" }));
    expect(store().playing).toBe(false);
  });

  it("explains when the heatmap cannot be loaded", async () => {
    vi.restoreAllMocks();
    const message =
      "The weather forecast service is receiving too many requests. Try again in a minute.";
    stubApi({ "/api/v1/corridor-forecast": () => apiError(503, "upstream_rate_limited", message) });
    renderWithQueries(<ForecastBar />);

    expect(await screen.findByText(`Weather heatmap unavailable. ${message}`)).toBeVisible();
  });
});
