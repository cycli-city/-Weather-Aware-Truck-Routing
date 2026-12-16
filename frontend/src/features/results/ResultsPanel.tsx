import clsx from "clsx";
import { Pencil } from "lucide-react";
import { useId, useState, type KeyboardEvent } from "react";

import type { PlanResponse } from "../../api/types";
import { Alert } from "../../components/Alert";
import { Button } from "../../components/Button";
import { formatClock, formatPounds } from "../../lib/format";
import { useSelectedRoute } from "../../state/store";
import { CheckpointList } from "./CheckpointList";
import { DecisionMatrix } from "./DecisionMatrix";
import { RecommendationCard } from "./RecommendationCard";
import { RouteCard } from "./RouteCard";
import styles from "./ResultsPanel.module.css";

type Tab = "checkpoints" | "decision";
const TABS: readonly Tab[] = ["checkpoints", "decision"];

export function ResultsPanel({ plan, onEdit }: { plan: PlanResponse; onEdit: () => void }) {
  const selected = useSelectedRoute();
  const [tab, setTab] = useState<Tab>("checkpoints");
  const id = useId();
  const { inputs } = plan;

  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length] ?? "checkpoints";
    setTab(next);
    document.getElementById(`${id}-${next}-tab`)?.focus();
  };

  return (
    <div className={styles.results}>
      <section className={styles.summary} aria-label="Trip">
        <div className={styles.summaryText}>
          <p className={styles.endpoints}>
            {inputs.origin.label} <span aria-hidden="true">→</span>
            <span className="visually-hidden"> to </span> {inputs.destination.label}
          </p>
          <p className={clsx(styles.summaryMeta, "tabular")}>
            Departs {formatClock(inputs.departure_time)} · {formatPounds(inputs.load_weight_lb)} ·
            every {inputs.checkpoint_interval_mi} mi{inputs.hos_breaks ? " · HOS breaks" : ""}
          </p>
        </div>
        <Button
          size="sm"
          variant="ghost"
          icon={<Pencil size={13} aria-hidden="true" />}
          onClick={onEdit}
        >
          Edit
        </Button>
      </section>

      {plan.notices.map((notice) => (
        <Alert key={notice.code} tone={notice.severity === "warning" ? "warning" : "info"}>
          {notice.message}
        </Alert>
      ))}

      <RecommendationCard plan={plan} />

      <section className={styles.routes} aria-labelledby={`${id}-routes`}>
        <h2 id={`${id}-routes`} className={styles.sectionTitle}>
          Route options
        </h2>
        {plan.routes.map((route) => (
          <RouteCard key={route.id} route={route} selected={route.id === selected?.id} />
        ))}
      </section>

      <section className={styles.details}>
        <div role="tablist" aria-label="Route details" className={styles.tabs}>
          {TABS.map((name) => (
            <button
              key={name}
              id={`${id}-${name}-tab`}
              type="button"
              role="tab"
              aria-selected={tab === name}
              aria-controls={`${id}-${name}-panel`}
              tabIndex={tab === name ? 0 : -1}
              className={styles.tab}
              onClick={() => setTab(name)}
              onKeyDown={onTabKey}
            >
              {name === "checkpoints"
                ? `Checkpoints · Route ${selected?.id ?? ""}`
                : "How we decided"}
            </button>
          ))}
        </div>
        <div
          id={`${id}-${tab}-panel`}
          role="tabpanel"
          aria-labelledby={`${id}-${tab}-tab`}
          className={styles.panel}
        >
          {tab === "checkpoints" && selected ? <CheckpointList route={selected} /> : null}
          {tab === "decision" ? <DecisionMatrix plan={plan} /> : null}
        </div>
      </section>

      {plan.weather_sampling ? (
        <p className={styles.footnote}>
          Forecasts sampled at {plan.weather_sampling.locations} locations (
          {plan.weather_sampling.lattice_deg}° grid) at each checkpoint’s ETA.
        </p>
      ) : null}
    </div>
  );
}
