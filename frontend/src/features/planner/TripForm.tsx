import { ArrowUpDown, Clock, Truck } from "lucide-react";
import { useId, useMemo, useState, type SubmitEvent } from "react";

import { usePlanTrip, useRules } from "../../api/queries";
import { Alert } from "../../components/Alert";
import { Button } from "../../components/Button";
import { SegmentedControl } from "../../components/SegmentedControl";
import { Switch } from "../../components/Switch";
import { roundUpToMinutes, toLocalInputValue } from "../../lib/datetime";
import { localTimeZoneName } from "../../lib/format";
import { EXAMPLE_TRIPS, type ExampleTrip } from "./examples";
import { LocationField } from "./LocationField";
import styles from "./TripForm.module.css";
import {
  CHECKPOINT_INTERVALS,
  MAX_LOAD_LB,
  defaultTripForm,
  departureBounds,
  loadRuleHint,
  toPlanRequest,
  validateTripForm,
  type TripFormValues,
} from "./tripForm";

const INTERVAL_OPTIONS = CHECKPOINT_INTERVALS.map((miles) => ({
  value: miles,
  label: `${miles} mi`,
}));

export function TripForm() {
  const [values, setValues] = useState<TripFormValues>(() => defaultTripForm(new Date()));
  const [submitted, setSubmitted] = useState(false);
  const planTrip = usePlanTrip();
  const rules = useRules();
  const departureId = useId();
  const loadId = useId();

  const now = useMemo(() => new Date(), []);
  const bounds = departureBounds(now);
  const errors = validateTripForm(values, new Date());
  const shown = submitted ? errors : {};

  const update = <K extends keyof TripFormValues>(key: K, value: TripFormValues[K]) =>
    setValues((current) => ({ ...current, [key]: value }));

  const plan = (next: TripFormValues) => {
    setSubmitted(true);
    if (Object.keys(validateTripForm(next, new Date())).length === 0) {
      planTrip.mutate(toPlanRequest(next));
    }
  };

  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    plan(values);
  };

  const runExample = (example: ExampleTrip) => {
    const next = {
      ...values,
      origin: example.origin,
      destination: example.destination,
      departureLocal: toLocalInputValue(roundUpToMinutes(new Date(), 15)),
    };
    setValues(next);
    plan(next);
  };

  return (
    <form className={styles.form} onSubmit={onSubmit} noValidate aria-label="Plan a trip">
      <div className={styles.endpoints}>
        <LocationField
          label="From"
          placeholder="City, ZIP or “lat, lon”"
          value={values.origin}
          onChange={(origin) => update("origin", origin)}
          error={shown.origin}
        />
        <button
          type="button"
          className={styles.swap}
          aria-label="Swap origin and destination"
          title="Swap origin and destination"
          onClick={() =>
            setValues((current) => ({
              ...current,
              origin: current.destination,
              destination: current.origin,
            }))
          }
        >
          <ArrowUpDown size={15} aria-hidden="true" />
        </button>
        <LocationField
          label="To"
          placeholder="City, ZIP or “lat, lon”"
          value={values.destination}
          onChange={(destination) => update("destination", destination)}
          error={shown.destination}
        />
      </div>

      <div className={styles.grid}>
        <div className={styles.field}>
          <label htmlFor={departureId} className={styles.label}>
            Departure <span className={styles.labelNote}>({localTimeZoneName()})</span>
          </label>
          <div className={styles.inputWithAction}>
            <input
              id={departureId}
              type="datetime-local"
              className={styles.input}
              value={values.departureLocal}
              min={bounds.min}
              max={bounds.max}
              aria-invalid={shown.departureLocal ? true : undefined}
              aria-describedby={shown.departureLocal ? `${departureId}-error` : undefined}
              onChange={(event) => update("departureLocal", event.target.value)}
            />
            <button
              type="button"
              className={styles.inlineAction}
              title="Depart now"
              aria-label="Set departure to now"
              onClick={() =>
                update("departureLocal", toLocalInputValue(roundUpToMinutes(new Date(), 5)))
              }
            >
              <Clock size={14} aria-hidden="true" />
            </button>
          </div>
          {shown.departureLocal ? (
            <p id={`${departureId}-error`} className={styles.error}>
              {shown.departureLocal}
            </p>
          ) : null}
        </div>

        <div className={styles.field}>
          <label htmlFor={loadId} className={styles.label}>
            Load weight
          </label>
          <div className={styles.inputWithSuffix}>
            <input
              id={loadId}
              type="number"
              inputMode="numeric"
              min={0}
              max={MAX_LOAD_LB}
              step={500}
              className={styles.input}
              value={values.loadLb}
              aria-invalid={shown.loadLb ? true : undefined}
              aria-describedby={`${loadId}-hint`}
              onChange={(event) => update("loadLb", event.target.value)}
            />
            <span className={styles.suffix}>lb</span>
          </div>
          {shown.loadLb ? <p className={styles.error}>{shown.loadLb}</p> : null}
        </div>
      </div>
      <p id={`${loadId}-hint`} className={styles.hint}>
        <Truck size={13} aria-hidden="true" /> {loadRuleHint(rules.data, Number(values.loadLb))}
      </p>

      <SegmentedControl
        legend="Weather checkpoints every"
        options={INTERVAL_OPTIONS}
        value={values.intervalMi}
        onChange={(intervalMi) => update("intervalMi", intervalMi)}
      />

      <Switch
        label="Hours-of-service breaks"
        description="30-min break after 8 h and a 10-h rest after 11 h of driving"
        checked={values.hosBreaks}
        onChange={(hosBreaks) => update("hosBreaks", hosBreaks)}
      />

      {planTrip.error ? (
        <Alert tone="error" title="Couldn’t plan this trip">
          {planTrip.error.message}
          {planTrip.error.retryAfterS
            ? ` Try again in about ${Math.ceil(planTrip.error.retryAfterS)} s.`
            : null}
        </Alert>
      ) : null}

      <Button type="submit" variant="primary" loading={planTrip.isPending}>
        {planTrip.isPending ? "Planning routes & forecasts…" : "Plan routes"}
      </Button>

      <div className={styles.examples}>
        <span className={styles.examplesLabel}>Try an example</span>
        <div className={styles.exampleList}>
          {EXAMPLE_TRIPS.map((example) => (
            <button
              key={example.name}
              type="button"
              className={styles.example}
              disabled={planTrip.isPending}
              onClick={() => runExample(example)}
            >
              {example.name}
            </button>
          ))}
        </div>
      </div>
    </form>
  );
}
