import clsx from "clsx";
import { Eye, EyeOff, Pause, Play } from "lucide-react";
import { useMemo, type KeyboardEvent } from "react";

import { useCorridorForecast } from "../../api/queries";
import type { PlanResponse, Route } from "../../api/types";
import { SegmentedControl } from "../../components/SegmentedControl";
import { Spinner } from "../../components/Spinner";
import { formatClock, formatOffset } from "../../lib/format";
import { useElementWidth } from "../../lib/hooks";
import { buildMotion, riskTimeline } from "../../lib/motion";
import { RISK_STYLES } from "../../lib/risk";
import { FORECAST_HOURS, usePlannerStore, useSelectedRoute } from "../../state/store";
import type { HeatmapMode } from "../heatmap/ramps";
import styles from "./ForecastBar.module.css";
import { Legend } from "./Legend";
import { groupArrivals, tickMarks } from "./timeline";
import { usePlayback } from "./usePlayback";

const MODE_OPTIONS: readonly { value: HeatmapMode; label: string }[] = [
  { value: "risk", label: "Risk" },
  { value: "wind", label: "Wind" },
  { value: "rain", label: "Rain" },
  { value: "snow", label: "Snow" },
];
const percent = (hours: number) => `${(100 * Math.min(hours, FORECAST_HOURS)) / FORECAST_HOURS}%`;

/** Forecast time controls: what the map shows at departure + 0…48 hours. */
export function ForecastBar() {
  const plan = usePlannerStore((state) => state.plan);
  usePlayback();
  if (!plan) return null;
  return <ForecastControls plan={plan} />;
}

function ForecastControls({ plan }: { plan: PlanResponse }) {
  const hour = usePlannerStore((state) => state.forecastHour);
  const playing = usePlannerStore((state) => state.playing);
  const mode = usePlannerStore((state) => state.heatmapMode);
  const visible = usePlannerStore((state) => state.heatmapVisible);
  const { setForecastHour, setPlaying, setHeatmapMode, setHeatmapVisible } =
    usePlannerStore.getState();
  const selected = useSelectedRoute();
  const heatmap = useCorridorForecast(plan);
  const [timelineRef, timelineWidth] = useElementWidth<HTMLDivElement>();

  const departureMs = Date.parse(plan.inputs.departure_time);
  const shownTime = departureMs + hour * 3_600_000;

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    const step = event.shiftKey ? 6 : 1;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      setForecastHour(Math.floor(hour) + step);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      setForecastHour(Math.ceil(hour) - step);
    } else if (event.key === " ") {
      event.preventDefault();
      setPlaying(!playing);
    }
  };

  return (
    <section className={styles.bar} aria-label="Forecast timeline">
      <div className={styles.topRow}>
        <button
          type="button"
          className={styles.play}
          aria-label={playing ? "Pause forecast playback" : "Play forecast"}
          onClick={() => setPlaying(!playing)}
        >
          {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
        </button>
        <div className={styles.readout} aria-live="off">
          <span className={clsx(styles.clock, "tabular")}>{formatClock(shownTime)}</span>
          <span className={clsx(styles.offset, "tabular")}>
            {hour === 0 ? "Departure" : `${formatOffset(hour * 3600)} after departure`}
          </span>
        </div>
        <div className={styles.status}>
          {heatmap.isPending ? (
            <>
              <Spinner size={12} /> Loading weather along the corridor…
            </>
          ) : heatmap.isError ? (
            <span className={styles.error} role="status">
              Weather heatmap unavailable. {heatmap.error.message}
            </span>
          ) : null}
        </div>
        <div className={styles.modes}>
          <SegmentedControl
            legend="Heatmap layer"
            hideLegend
            size="sm"
            options={MODE_OPTIONS}
            value={mode}
            onChange={setHeatmapMode}
          />
          <button
            type="button"
            className={styles.iconButton}
            aria-pressed={visible}
            aria-label={visible ? "Hide weather heatmap" : "Show weather heatmap"}
            onClick={() => setHeatmapVisible(!visible)}
          >
            {visible ? (
              <Eye size={16} aria-hidden="true" />
            ) : (
              <EyeOff size={16} aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      <div className={styles.timeline} ref={timelineRef}>
        {selected ? <RiskTrack route={selected} /> : null}
        <ArrivalFlags routes={plan.routes} selectedId={selected?.id} widthPx={timelineWidth} />
        <input
          type="range"
          className={styles.slider}
          min={0}
          max={FORECAST_HOURS}
          step={0.25}
          value={hour}
          aria-label="Forecast hour after departure"
          aria-valuetext={`${formatClock(shownTime)}, ${formatOffset(hour * 3600)} after departure`}
          onChange={(event) => setForecastHour(Number(event.target.value))}
          onKeyDown={onKeyDown}
          onPointerDown={() => setPlaying(false)}
        />
      </div>
      <Ticks departureMs={departureMs} widthPx={timelineWidth} />
      <div className={styles.legend}>
        <Legend mode={mode} />
      </div>
    </section>
  );
}

/** The selected route's risk over time, as experienced by the truck. */
function RiskTrack({ route }: { route: Route }) {
  const segments = useMemo(() => riskTimeline(route, buildMotion(route)), [route]);
  return (
    <div className={styles.track} aria-hidden="true">
      {segments
        .filter((segment) => segment.startS < FORECAST_HOURS * 3600)
        .map((segment) => (
          <span
            key={segment.startS}
            className={clsx(styles.segment, segment.kind === "stopped" && styles.stopped)}
            style={{
              left: percent(segment.startS / 3600),
              width: `calc(${percent(segment.endS / 3600)} - ${percent(segment.startS / 3600)})`,
              background:
                segment.kind === "risk" && segment.level
                  ? RISK_STYLES[segment.level].color
                  : undefined,
            }}
          />
        ))}
    </div>
  );
}

function ArrivalFlags({
  routes,
  selectedId,
  widthPx,
}: {
  routes: readonly Route[];
  selectedId: string | undefined;
  widthPx: number;
}) {
  return (
    <>
      {groupArrivals(routes, widthPx).map((group) => (
        <span
          key={group.routes[0]?.id}
          className={clsx(
            styles.flag,
            group.routes.some((route) => route.id === selectedId) && styles.flagSelected,
          )}
          style={{ left: percent(group.hours) }}
          title={group.routes
            .map((route) => `Route ${route.id} arrives ${formatClock(route.arrival_time)}`)
            .join("\n")}
          aria-hidden="true"
        >
          {group.routes.map((route) => route.id).join(" ")}
        </span>
      ))}
    </>
  );
}

function Ticks({ departureMs, widthPx }: { departureMs: number; widthPx: number }) {
  return (
    <div className={styles.ticks} aria-hidden="true">
      {tickMarks(departureMs, widthPx).map((tick) => (
        <span key={tick.hours} className={styles.tick} style={{ left: percent(tick.hours) }}>
          {tick.label}
        </span>
      ))}
    </div>
  );
}
