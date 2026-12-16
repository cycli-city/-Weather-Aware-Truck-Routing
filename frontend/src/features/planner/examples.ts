import type { LocationValue } from "./tripForm";

export interface ExampleTrip {
  readonly name: string;
  readonly origin: LocationValue;
  readonly destination: LocationValue;
}

const place = (label: string, lat: number, lon: number): LocationValue => ({ label, lat, lon });

/** One-click demo trips with interesting alternatives (mountain passes, plains, long haul). */
export const EXAMPLE_TRIPS: readonly ExampleTrip[] = [
  {
    name: "Denver → Salt Lake City",
    origin: place("Denver, CO", 39.73915, -104.9847),
    destination: place("Salt Lake City, UT", 40.76078, -111.89105),
  },
  {
    name: "Chicago → Denver",
    origin: place("Chicago, IL", 41.85003, -87.65005),
    destination: place("Denver, CO", 39.73915, -104.9847),
  },
  {
    name: "Seattle → Billings",
    origin: place("Seattle, WA", 47.60621, -122.33207),
    destination: place("Billings, MT", 45.78329, -108.50069),
  },
  {
    name: "Dallas → Atlanta",
    origin: place("Dallas, TX", 32.78306, -96.80667),
    destination: place("Atlanta, GA", 33.749, -84.38798),
  },
];
