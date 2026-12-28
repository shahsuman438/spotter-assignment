import { Popup } from 'react-map-gl/maplibre'
import type { Checkpoint, Route } from '../../api/types.ts'
import { formatDateTime, formatMiles } from '../../lib/format.ts'
import { RISK_LABEL, riskColor, riskLabel } from '../../lib/risk.ts'

interface Props {
  route: Route
  checkpoint: Checkpoint
  pinned: boolean
  onClose: () => void
}

export function CheckpointPopup({ route, checkpoint: cp, pinned, onClose }: Props) {
  const w = cp.weather
  return (
    <Popup
      longitude={cp.lon}
      latitude={cp.lat}
      anchor="bottom"
      // Clear of the largest marker (10 px radius) so the popup never sits under the cursor.
      offset={18}
      // Our own close button instead of MapLibre's: MapLibre also fires `close` when React
      // unmounts a popup (StrictMode does this in dev), which would unpin it by accident.
      closeButton={false}
      closeOnClick={false}
      maxWidth="280px"
      className="checkpoint-popup"
    >
      {pinned && (
        <button type="button" className="checkpoint-popup__close" aria-label="Close" onClick={onClose}>
          ×
        </button>
      )}
      <p className="checkpoint-popup__route">
        Route {route.id} · mile {formatMiles(cp.mile).replace(' mi', '')}
      </p>
      <p className="checkpoint-popup__level">
        <span
          className="swatch swatch--round"
          style={{ background: riskColor(cp.level) }}
          aria-hidden="true"
        />
        <strong>{riskLabel(cp.level)}</strong>
      </p>
      <dl className="checkpoint-popup__grid">
        <dt>ETA</dt>
        <dd>{formatDateTime(cp.eta)}</dd>
        {w && (
          <>
            <dt>Wind</dt>
            <dd>
              {w.wind_mph.toFixed(0)} mph <span className="muted">(gusts {w.gust_mph.toFixed(0)})</span>
              {cp.levels && <LevelNote level={cp.levels.wind} />}
            </dd>
            <dt>Rain</dt>
            <dd>
              {w.rain_in_hr.toFixed(2)} in/hr
              {cp.levels && <LevelNote level={cp.levels.rain} />}
            </dd>
            <dt>Snow</dt>
            <dd>
              {w.snow_in_hr.toFixed(2)} in/hr
              {cp.levels && <LevelNote level={cp.levels.snow} />}
            </dd>
          </>
        )}
      </dl>
      <p className="checkpoint-popup__reason">{cp.reason}</p>
      {w && <p className="muted small">Forecast for {formatDateTime(w.forecast_hour)}</p>}
    </Popup>
  )
}

function LevelNote({ level }: { level: keyof typeof RISK_LABEL }) {
  return level === 'low' ? null : <span className="muted"> · {RISK_LABEL[level]}</span>
}
