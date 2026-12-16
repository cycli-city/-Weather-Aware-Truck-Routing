import { Sparkles } from "lucide-react";

import type { PlanResponse } from "../../api/types";
import styles from "./RecommendationCard.module.css";

export function RecommendationCard({ plan }: { plan: PlanResponse }) {
  const { recommendation } = plan;
  const route = plan.routes.find((candidate) => candidate.id === recommendation.route_id);
  return (
    <section className={styles.card} aria-labelledby="recommendation-title">
      <div className={styles.heading}>
        <Sparkles size={16} aria-hidden="true" />
        <h2 id="recommendation-title" className={styles.title}>
          Recommended: Route {recommendation.route_id}
          {route ? <span className={styles.label}> · {route.label}</span> : null}
        </h2>
      </div>
      <p className={styles.rationale}>{recommendation.rationale}</p>
    </section>
  );
}
