/**
 * API fixtures exported by the backend (`manage.py export_demo_fixtures`):
 * real routes through a synthetic storm, serialized by the real serializers,
 * whose shape the backend's contract tests validate against the OpenAPI schema.
 */
import corridorJson from "../../e2e/fixtures/corridor-forecast.json";
import planJson from "../../e2e/fixtures/plan.json";
import rulesJson from "../../e2e/fixtures/rules.json";
import type { CorridorForecast, PlanResponse, Rules } from "../api/types";

// JSON imports widen string enums to `string`; the backend guarantees the shape.
export const planFixture = planJson as unknown as PlanResponse;
export const corridorFixture = corridorJson as unknown as CorridorForecast;
export const rulesFixture = rulesJson as unknown as Rules;
