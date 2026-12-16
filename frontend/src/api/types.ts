/**
 * Friendly names for the API contract. Everything here is derived from the
 * types generated from the backend's OpenAPI schema (`npm run gen:api`), so a
 * contract change on the server surfaces as a compile error in the client.
 */
import type { components } from "./schema.gen";

type Schemas = components["schemas"];

export type PlanRequest = Schemas["PlanRequest"];
export type PlanResponse = Schemas["PlanResponse"];
export type Route = Schemas["Route"];
export type Checkpoint = Schemas["Checkpoint"];
export type Stop = Schemas["Stop"];
export type RoutePath = Schemas["Path"];
export type RiskProfile = Schemas["RiskProfile"];
export type RiskAssessment = Schemas["RiskAssessment"];
export type HazardAssessment = Schemas["Hazard"];
export type WeatherConditions = Schemas["WeatherConditions"];
export type Recommendation = Schemas["Recommendation"];
export type CriterionRow = Schemas["CriterionRow"];
export type Notice = Schemas["Notice"];
export type CorridorRequest = Schemas["CorridorRequest"];
export type CorridorForecast = Schemas["CorridorForecast"];
export type Place = Schemas["Place"];
export type GeocodeResponse = Schemas["GeocodeResponse"];
export type Rules = Schemas["Rules"];
export type HazardRule = Schemas["HazardRule"];

export type RiskLevel = Schemas["RiskLevelEnum"];
export type Hazard = Schemas["HazardEnum"];
export type Criterion = Schemas["CriterionEnum"];
export type CheckpointInterval = Schemas["CheckpointIntervalMiEnum"];

/** The server's error envelope: `{"error": {"code", "message", "details"?}}`. */
export type ErrorBody = Schemas["Error"];
