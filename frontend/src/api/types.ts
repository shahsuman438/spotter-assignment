/** Types mirroring the backend API (spec section 10). */

export type RiskLevelKey = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel'

export interface Place {
  label: string
  lat: number
  lon: number
}

export interface CheckpointWeather {
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
  forecast_hour: string
}

export interface Checkpoint {
  index: number
  mile: number
  lat: number
  lon: number
  eta: string
  weather: CheckpointWeather | null
  levels: { wind: RiskLevelKey; rain: RiskLevelKey; snow: RiskLevelKey } | null
  load_rule_applied: string | null
  /** null when weather was unavailable for this checkpoint. */
  level: RiskLevelKey | null
  reason: string
}

export interface RouteSummary {
  level_miles: Record<RiskLevelKey, number>
  unknown_miles: number
  avg_risk_score: number | null
  max_level: RiskLevelKey | null
  rank: number
}

export interface Route {
  id: string
  label: string
  is_generated_alternative: boolean
  /** [[lon, lat], ...] */
  geometry: [number, number][]
  /** Seconds from departure at each geometry vertex. */
  vertex_offsets_s: number[]
  distance_mi: number
  duration_s: number
  arrival_time: string
  summary: RouteSummary
  checkpoints: Checkpoint[]
}

export interface TripPlan {
  trip_id: string
  recommended_route_id: string
  recommendation_reason: string
  departure_time: string
  load_weight_lb: number
  sample_interval_mi: number
  origin: Place
  destination: Place
  routes: Route[]
  warnings: string[]
}

export interface PlanRequest {
  origin: Place
  destination: Place
  departure_time: string
  load_weight_lb: number
  sample_interval_mi: 10 | 25 | 50
}

export type HeatmapMetricKey = 'risk' | 'wind' | 'rain' | 'snow'

export interface HeatmapMetric {
  unit: string
  /** Stored byte = value * per_unit. */
  per_unit: number
  display_max: number
  /** base64 Uint8Array, (hours + 1) x points, row-major by hour. */
  data: string
}

export interface Heatmap {
  start_hour: string
  hours: number
  spacing_deg: number
  /** [[lon, lat], ...] */
  points: [number, number][]
  missing_value: number
  metrics: Record<HeatmapMetricKey, HeatmapMetric>
  partial: boolean
}
