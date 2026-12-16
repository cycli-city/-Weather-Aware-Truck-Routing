import { CloudLightning } from "lucide-react";
import { useState } from "react";

import { Button } from "../../components/Button";
import { usePlannerStore } from "../../state/store";
import { TripForm } from "../planner/TripForm";
import { ResultsPanel } from "../results/ResultsPanel";
import styles from "./Sidebar.module.css";

export function Sidebar() {
  const plan = usePlannerStore((state) => state.plan);
  // The form reopens for the plan being edited; a new plan closes it again.
  const [editingPlanId, setEditingPlanId] = useState<string | null>(null);
  const editing = plan === null || editingPlanId === plan.plan_id;

  return (
    <div className={styles.sidebar}>
      <header className={styles.header}>
        <span className={styles.logo} aria-hidden="true">
          <CloudLightning size={18} />
        </span>
        <div>
          <h1 className={styles.title}>Weather-Aware Truck Routing</h1>
          <p className={styles.subtitle}>The safest route for your load, departure and weather</p>
        </div>
      </header>

      <div className={styles.content}>
        <div hidden={!editing} className={styles.formCard}>
          {plan ? (
            <div className={styles.formHeader}>
              <h2 className={styles.formTitle}>Edit trip</h2>
              <Button size="sm" variant="ghost" onClick={() => setEditingPlanId(null)}>
                Back to results
              </Button>
            </div>
          ) : null}
          <TripForm />
        </div>
        {plan && !editing ? (
          <ResultsPanel plan={plan} onEdit={() => setEditingPlanId(plan.plan_id)} />
        ) : null}
        {!plan ? <HowItWorks /> : null}
      </div>

      <footer className={styles.footer}>
        Routing © OpenStreetMap contributors (Valhalla, OSRM) · Weather & geocoding: Open-Meteo
      </footer>
    </div>
  );
}

function HowItWorks() {
  return (
    <section className={styles.how} aria-labelledby="how-title">
      <h2 id="how-title" className={styles.howTitle}>
        How it works
      </h2>
      <ol className={styles.howList}>
        <li>Three truck route options are generated for your trip.</li>
        <li>
          Every 10, 25 or 50 miles, the forecast is read for the time your truck will actually be
          there — including hours-of-service breaks.
        </li>
        <li>Wind, rain and snow are classified with load-aware risk rules.</li>
        <li>
          The route with the fewest No-Travel, Severe and High miles wins; then lower average risk;
          then the faster trip.
        </li>
      </ol>
    </section>
  );
}
