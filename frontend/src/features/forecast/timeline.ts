/** Pure layout helpers for the forecast timeline (ticks and arrival flags). */
import type { Route } from "../../api/types";
import { FORECAST_HOURS } from "../../state/store";

/** Tick spacings to choose from, densest first, and the room each label needs. */
const TICK_SPACINGS_HOURS = [6, 12, 24] as const;
const MIN_TICK_GAP_PX = 64;
/** Arrival flags closer than this share one flag instead of overlapping. */
const MIN_FLAG_GAP_PX = 22;

export interface ArrivalGroup {
  readonly hours: number;
  readonly routes: readonly Route[];
}

/**
 * Arrivals within the forecast window, in order, merged where their flags would
 * overlap on a timeline `widthPx` wide (unmeasured: within an hour).
 */
export function groupArrivals(routes: readonly Route[], widthPx: number): ArrivalGroup[] {
  const mergeHours = widthPx > 0 ? (MIN_FLAG_GAP_PX / widthPx) * FORECAST_HOURS : 1;
  const groups: { hours: number; routes: Route[] }[] = [];
  const arriving = routes
    .filter((route) => route.travel_time_s / 3600 <= FORECAST_HOURS)
    .toSorted((a, b) => a.travel_time_s - b.travel_time_s);
  for (const route of arriving) {
    const hours = route.travel_time_s / 3600;
    const last = groups.at(-1);
    if (last && hours - last.hours < mergeHours) last.routes.push(route);
    else groups.push({ hours, routes: [route] });
  }
  return groups;
}

/** Tick positions and labels: as dense as the width allows, naming each new day. */
export function tickMarks(
  departureMs: number,
  widthPx: number,
): { hours: number; label: string }[] {
  const spacing =
    widthPx === 0
      ? TICK_SPACINGS_HOURS[0]
      : (TICK_SPACINGS_HOURS.find(
          (hours) => (widthPx * hours) / FORECAST_HOURS >= MIN_TICK_GAP_PX,
        ) ?? FORECAST_HOURS);
  let previousDay = "";
  return Array.from({ length: Math.floor(FORECAST_HOURS / spacing) + 1 }, (_, index) => {
    const hours = index * spacing;
    const time = new Date(departureMs + hours * 3_600_000);
    const day = time.toDateString();
    const label = time.toLocaleString(
      "en-US",
      day === previousDay ? { hour: "numeric" } : { weekday: "short", hour: "numeric" },
    );
    previousDay = day;
    return { hours, label };
  });
}
