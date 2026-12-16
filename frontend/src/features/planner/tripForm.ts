import type { CheckpointInterval, PlanRequest, Rules } from "../../api/types";
import { fromLocalInputValue, roundUpToMinutes, toLocalInputValue } from "../../lib/datetime";
import { formatPounds } from "../../lib/format";
import { RISK_STYLES } from "../../lib/risk";

export interface LocationValue {
  readonly label: string;
  readonly lat: number;
  readonly lon: number;
}

export interface TripFormValues {
  origin: LocationValue | null;
  destination: LocationValue | null;
  /** `datetime-local` value in the viewer's time zone. */
  departureLocal: string;
  /** Raw text of the load input; validated before use. */
  loadLb: string;
  intervalMi: CheckpointInterval;
  hosBreaks: boolean;
}

export type TripFormErrors = Partial<Record<keyof TripFormValues, string>>;

export const CHECKPOINT_INTERVALS: readonly CheckpointInterval[] = [10, 25, 50];
export const MAX_LOAD_LB = 80_000;
const DEPARTURE_GRACE_MS = 60 * 60_000;
const MAX_DEPARTURE_AHEAD_MS = 7 * 24 * 60 * 60_000;
const ONE_MILE_DEG = 0.0145; // roughly one mile of latitude

export function defaultTripForm(now: Date): TripFormValues {
  return {
    origin: null,
    destination: null,
    departureLocal: toLocalInputValue(roundUpToMinutes(now, 15)),
    loadLb: "42000",
    intervalMi: 25,
    hosBreaks: true,
  };
}

export function departureBounds(now: Date): { min: string; max: string } {
  return {
    min: toLocalInputValue(new Date(now.getTime() - DEPARTURE_GRACE_MS)),
    max: toLocalInputValue(new Date(now.getTime() + MAX_DEPARTURE_AHEAD_MS)),
  };
}

/** Client-side checks mirroring the API's, with friendlier wording. */
export function validateTripForm(values: TripFormValues, now: Date): TripFormErrors {
  const errors: TripFormErrors = {};
  if (!values.origin) errors.origin = "Choose a starting point from the suggestions.";
  if (!values.destination) errors.destination = "Choose a destination from the suggestions.";
  if (values.origin && values.destination && isSamePlace(values.origin, values.destination)) {
    errors.destination = "Destination must differ from the starting point.";
  }

  const departure = fromLocalInputValue(values.departureLocal);
  if (!departure) {
    errors.departureLocal = "Enter a departure date and time.";
  } else if (departure.getTime() < now.getTime() - DEPARTURE_GRACE_MS) {
    errors.departureLocal = "Departure is in the past.";
  } else if (departure.getTime() > now.getTime() + MAX_DEPARTURE_AHEAD_MS) {
    errors.departureLocal = "Departure must be within the next 7 days (forecast range).";
  }

  const load = Number(values.loadLb);
  if (values.loadLb.trim() === "" || !Number.isFinite(load)) {
    errors.loadLb = "Enter the load weight in pounds.";
  } else if (load < 0 || load > MAX_LOAD_LB) {
    errors.loadLb = `Load must be between 0 and ${MAX_LOAD_LB.toLocaleString("en-US")} lb.`;
  }
  return errors;
}

function isSamePlace(a: LocationValue, b: LocationValue): boolean {
  return Math.abs(a.lat - b.lat) < ONE_MILE_DEG && Math.abs(a.lon - b.lon) < ONE_MILE_DEG;
}

/** Build the API request from values that passed validation. */
export function toPlanRequest(values: TripFormValues): PlanRequest {
  const { origin, destination } = values;
  const departure = fromLocalInputValue(values.departureLocal);
  if (!origin || !destination || !departure) throw new Error("Trip form is incomplete.");
  return {
    origin: { lat: origin.lat, lon: origin.lon, label: origin.label },
    destination: { lat: destination.lat, lon: destination.lon, label: destination.label },
    departure_time: departure.toISOString(),
    load_weight_lb: Number(values.loadLb),
    checkpoint_interval_mi: values.intervalMi,
    hos_breaks: values.hosBreaks,
  };
}

/** Explains which load rules apply to the entered weight, from the server's rule set. */
export function loadRuleHint(rules: Rules | undefined, loadLb: number): string {
  if (!rules || !Number.isFinite(loadLb)) return "Heavier loads face stricter wind limits.";
  const applicable = rules.load_rules
    .filter((rule) => rule.min_load_lb !== null && loadLb > rule.min_load_lb)
    .sort((a, b) => a.min_wind_mph - b.min_wind_mph);
  if (applicable.length === 0) {
    const lightest = Math.min(...rules.load_rules.map((rule) => rule.min_load_lb ?? Infinity));
    return `Standard wind limits apply (stricter limits start above ${formatPounds(lightest)}).`;
  }
  const effects = applicable.map((rule) => {
    const band =
      rule.max_wind_mph === null
        ? `≥${rule.min_wind_mph}`
        : `${rule.min_wind_mph}–${rule.max_wind_mph - 1}`;
    return `${band} mph winds count as ${RISK_STYLES[rule.level].label}`;
  });
  return `At this weight, ${effects.join(" and ")}.`;
}
