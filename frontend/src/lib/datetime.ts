/** Helpers for `<input type="datetime-local">`, whose value is local wall-clock time. */

const pad = (value: number) => String(value).padStart(2, "0");

/** `Date` → `"2026-12-16T15:45"` in the viewer's time zone. */
export function toLocalInputValue(date: Date): string {
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

/** `"2026-12-16T15:45"` (local time) → `Date`, or `null` if malformed. */
export function fromLocalInputValue(value: string): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null;
  const date = new Date(value); // ECMAScript parses offset-less date-times as local time
  return Number.isNaN(date.getTime()) ? null : date;
}

export function roundUpToMinutes(date: Date, minutes: number): Date {
  const step = minutes * 60_000;
  return new Date(Math.ceil(date.getTime() / step) * step);
}
