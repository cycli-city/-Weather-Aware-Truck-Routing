/** Display formatting. All times render in the viewer's local time zone. */

const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const oneDecimal = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

/** `"1,004"` (whole miles from 100 up, one decimal below). */
export function formatMileNumber(miles: number): string {
  return miles >= 100 ? integer.format(miles) : oneDecimal.format(miles);
}

export function formatMiles(miles: number): string {
  return `${formatMileNumber(miles)} mi`;
}

export function formatPounds(pounds: number): string {
  return `${integer.format(pounds)} lb`;
}

/** `"17h 49m"`, `"45m"`; minutes are rounded half up. */
export function formatDuration(seconds: number): string {
  const totalMinutes = Math.floor(Math.max(0, seconds) / 60 + 0.5);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours > 0 ? `${hours}h ${String(minutes).padStart(2, "0")}m` : `${minutes}m`;
}

/** `"+5h 20m"` relative to the departure. */
export function formatOffset(seconds: number): string {
  return `${seconds < 0 ? "−" : "+"}${formatDuration(Math.abs(seconds))}`;
}

const clockFormat = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});
const dayFormat = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
});
const timeZoneFormat = new Intl.DateTimeFormat("en-US", { timeZoneName: "short" });

export function toDate(value: string | number | Date): Date {
  return value instanceof Date ? value : new Date(value);
}

/** `"Wed 3:40 PM"` */
export function formatClock(value: string | number | Date): string {
  return clockFormat.format(toDate(value));
}

/** `"Wed, Dec 16"` */
export function formatDay(value: string | number | Date): string {
  return dayFormat.format(toDate(value));
}

/** The viewer's time zone abbreviation, e.g. `"CST"`. */
export function localTimeZoneName(at: Date = new Date()): string {
  return timeZoneFormat.formatToParts(at).find((part) => part.type === "timeZoneName")?.value ?? "";
}

export function formatValue(value: number, unit: string, digits: number): string {
  return `${value.toFixed(digits)} ${unit}`;
}
