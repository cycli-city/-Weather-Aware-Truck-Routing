import clsx from "clsx";

import type { CriterionRow, PlanResponse } from "../../api/types";
import { formatDuration } from "../../lib/format";
import styles from "./DecisionMatrix.module.css";

function formatCriterion(row: CriterionRow, value: number | undefined): string {
  if (value === undefined) return "–";
  if (row.unit === "s") return formatDuration(value);
  if (row.unit === "mi") return `${value.toLocaleString("en-US", { maximumFractionDigits: 1 })} mi`;
  return value.toFixed(2);
}

/** The ranking criteria, in priority order, for every route: the decision made visible. */
export function DecisionMatrix({ plan }: { plan: PlanResponse }) {
  const { recommendation } = plan;
  const routeIds = plan.routes.map((route) => route.id);
  return (
    <div className={styles.wrapper}>
      <p className={styles.intro}>
        Routes are compared on each criterion in order of priority; the first one that differs
        decides. Best values are highlighted.
      </p>
      <table className={styles.table}>
        <caption className="visually-hidden">How the recommended route was chosen</caption>
        <thead>
          <tr>
            <th scope="col">Priority</th>
            {routeIds.map((id) => (
              <th
                key={id}
                scope="col"
                className={clsx(styles.routeHead, id === recommendation.route_id && styles.winner)}
              >
                {id}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {recommendation.criteria.map((row, index) => {
            const decisive = row.key === recommendation.decisive_criterion;
            return (
              <tr key={row.key} className={clsx(decisive && styles.decisive)}>
                <th scope="row" className={styles.criterion}>
                  <span className={styles.rank}>{index + 1}</span>
                  {row.label}
                  {decisive ? <span className={styles.tag}>Decisive</span> : null}
                </th>
                {routeIds.map((id) => (
                  <td
                    key={id}
                    className={clsx(
                      "tabular",
                      row.best_route_ids.includes(id) && styles.best,
                      id === recommendation.route_id && styles.winnerCell,
                    )}
                  >
                    {formatCriterion(row, row.values[id])}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      {!recommendation.weather_aware ? (
        <p className={styles.note}>Weather was unavailable, so only travel time was compared.</p>
      ) : null}
    </div>
  );
}
