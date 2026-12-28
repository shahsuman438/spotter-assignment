import type { Route, TripPlan } from '../../api/types.ts'
import { formatDateTime, formatDuration, formatMiles } from '../../lib/format.ts'
import { riskLabel } from '../../lib/risk.ts'
import { RiskBar } from './RiskBar.tsx'

interface Props {
  plan: TripPlan
  selectedId: string
  onSelect: (routeId: string) => void
}

export function RouteList({ plan, selectedId, onSelect }: Props) {
  const ranked = [...plan.routes].sort((a, b) => a.summary.rank - b.summary.rank)
  return (
    <section className="route-list" aria-label="Route options">
      <div className="recommendation">
        <h2>Recommendation</h2>
        <p>{plan.recommendation_reason}</p>
        {plan.warnings.map((w) => (
          <p key={w} className="warning" role="note">
            <span aria-hidden="true">⚠</span> {w}
          </p>
        ))}
      </div>
      <ol className="route-list__items">
        {ranked.map((route) => (
          <li key={route.id}>
            <RouteCard
              route={route}
              recommended={route.id === plan.recommended_route_id}
              selected={route.id === selectedId}
              onSelect={() => onSelect(route.id)}
            />
          </li>
        ))}
      </ol>
    </section>
  )
}

interface CardProps {
  route: Route
  recommended: boolean
  selected: boolean
  onSelect: () => void
}

function RouteCard({ route, recommended, selected, onSelect }: CardProps) {
  const s = route.summary
  const noTravel = s.level_miles.no_travel > 0
  return (
    // The whole card is clickable for mouse users; the header button is the
    // keyboard / screen-reader control (block content can't live inside a <button>).
    <article className={`route-card${selected ? ' is-selected' : ''}`} onClick={onSelect}>
      <button type="button" className="route-card__header" aria-pressed={selected}>
        <span className="route-badge" aria-hidden="true">
          {route.id}
        </span>
        <span className="route-card__title">
          <span className="visually-hidden">Route {route.id}: </span>
          {route.label}
        </span>
        {recommended && <span className="tag tag--recommended">Recommended</span>}
      </button>

      <dl className="route-card__stats">
        <div>
          <dt>Distance</dt>
          <dd>{formatMiles(route.distance_mi)}</dd>
        </div>
        <div>
          <dt>Drive time</dt>
          <dd>{formatDuration(route.duration_s)}</dd>
        </div>
        <div>
          <dt>Arrives</dt>
          <dd>{formatDateTime(route.arrival_time, false)}</dd>
        </div>
        <div>
          <dt>Avg risk</dt>
          <dd>{s.avg_risk_score === null ? '—' : `${s.avg_risk_score.toFixed(2)} / 4`}</dd>
        </div>
      </dl>

      <RiskBar summary={s} />

      <p className="route-card__meta">
        Worst: <strong>{riskLabel(s.max_level)}</strong> · {route.checkpoints.length} checkpoints
        {route.is_generated_alternative && ' · generated alternative'}
      </p>
      {noTravel && (
        <p className="warning">
          <span aria-hidden="true">⛔</span> Crosses No Travel conditions (
          {formatMiles(s.level_miles.no_travel)})
        </p>
      )}
    </article>
  )
}
