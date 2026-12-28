import type { RouteSummary } from '../../api/types.ts'
import { formatMiles } from '../../lib/format.ts'
import { RISK_COLOR, RISK_LABEL, RISK_LEVELS, UNKNOWN_COLOR, UNKNOWN_LABEL } from '../../lib/risk.ts'

interface Segment {
  key: string
  label: string
  color: string
  miles: number
}

/** Miles per risk level as one stacked bar, with a matching text breakdown (no color-only meaning). */
export function RiskBar({ summary }: { summary: RouteSummary }) {
  const segments: Segment[] = RISK_LEVELS.map((level) => ({
    key: level,
    label: RISK_LABEL[level],
    color: RISK_COLOR[level],
    miles: summary.level_miles[level],
  }))
  if (summary.unknown_miles > 0) {
    segments.push({
      key: 'unknown',
      label: UNKNOWN_LABEL,
      color: UNKNOWN_COLOR,
      miles: summary.unknown_miles,
    })
  }
  const visible = segments.filter((s) => s.miles > 0)
  const total = visible.reduce((sum, s) => sum + s.miles, 0)

  return (
    <div className="risk-bar">
      <div
        className="risk-bar__track"
        role="img"
        aria-label={visible.map((s) => `${s.label} ${formatMiles(s.miles)}`).join(', ')}
      >
        {visible.map((s) => (
          <div
            key={s.key}
            className="risk-bar__segment"
            style={{ flexGrow: s.miles / total, background: s.color }}
            title={`${s.label}: ${formatMiles(s.miles)} (${Math.round((s.miles / total) * 100)}%)`}
          />
        ))}
      </div>
      <ul className="risk-bar__legend">
        {visible.map((s) => (
          <li key={s.key}>
            <span className="swatch" style={{ background: s.color }} aria-hidden="true" />
            {s.label} <strong>{formatMiles(s.miles)}</strong>
          </li>
        ))}
      </ul>
    </div>
  )
}
