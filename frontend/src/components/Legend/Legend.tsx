import { RISK_COLOR, RISK_LABEL, RISK_LEVELS, RISK_RADIUS } from '../../lib/risk.ts'

/** Checkpoint risk legend: color, size and name together, so no level is color-only. */
export function Legend() {
  return (
    <aside className="map-legend" aria-label="Checkpoint risk legend">
      <p className="map-legend__title">Checkpoint risk</p>
      <ul>
        {RISK_LEVELS.map((level) => (
          <li key={level}>
            <span className="map-legend__dot-box" aria-hidden="true">
              <span
                className="map-legend__dot"
                style={{
                  background: RISK_COLOR[level],
                  width: RISK_RADIUS[level] * 2,
                  height: RISK_RADIUS[level] * 2,
                }}
              />
            </span>
            {RISK_LABEL[level]}
          </li>
        ))}
      </ul>
      <p className="map-legend__title">Routes</p>
      <ul>
        <li>
          <span className="map-legend__line map-legend__line--selected" aria-hidden="true" />
          Selected
        </li>
        <li>
          <span className="map-legend__line" aria-hidden="true" />
          Alternatives
        </li>
      </ul>
    </aside>
  )
}
