import { useEffect } from "react";

import { usePrefersReducedMotion } from "../../lib/hooks";
import { FORECAST_HOURS, usePlannerStore } from "../../state/store";

/** Forecast hours advanced per second of playback. */
const HOURS_PER_SECOND = 3;
const REDUCED_MOTION_HOURS_PER_SECOND = 1;

/** Advances the forecast slider with requestAnimationFrame while playing. */
export function usePlayback(): void {
  const playing = usePlannerStore((state) => state.playing);
  const reducedMotion = usePrefersReducedMotion();

  useEffect(() => {
    if (!playing) return;
    const speed = reducedMotion ? REDUCED_MOTION_HOURS_PER_SECOND : HOURS_PER_SECOND;
    const { setForecastHour, setPlaying } = usePlannerStore.getState();
    if (usePlannerStore.getState().forecastHour >= FORECAST_HOURS) setForecastHour(0);

    let frame = 0;
    let previous = performance.now();
    const tick = (now: number) => {
      const hour = usePlannerStore.getState().forecastHour + ((now - previous) / 1000) * speed;
      previous = now;
      if (hour >= FORECAST_HOURS) {
        setForecastHour(FORECAST_HOURS);
        setPlaying(false);
        return;
      }
      setForecastHour(hour);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, reducedMotion]);
}
