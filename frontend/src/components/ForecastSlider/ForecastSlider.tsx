import { useEffect, useState } from 'react'
import type { HeatmapMetricKey } from '../../api/types.ts'
import { formatDateTime } from '../../lib/format.ts'
import type { Store } from '../../lib/store.ts'
import { useStoreValue } from '../../lib/store.ts'
import { HEAT_LEGEND_STOPS } from '../MapView/layers.ts'

const HOURS = 48
const PLAY_STEP_MS = 350

const METRICS: { key: HeatmapMetricKey; label: string; legend: string }[] = [
  { key: 'risk', label: 'Risk', legend: 'Risk level for this load (Low → No Travel)' },
  { key: 'wind', label: 'Wind', legend: 'Wind speed, 0 → 60+ mph' },
  { key: 'rain', label: 'Rain', legend: 'Rain rate, 0 → 1+ in/hr' },
  { key: 'snow', label: 'Snow', legend: 'Snowfall rate, 0 → 3+ in/hr' },
]

interface Props {
  hourStore: Store<number>
  startHour: Date
  metric: HeatmapMetricKey
  onMetricChange: (metric: HeatmapMetricKey) => void
  status: 'loading' | 'ready' | 'error'
  partial: boolean
}

export function ForecastSlider({ hourStore, startHour, metric, onMetricChange, status, partial }: Props) {
  const hour = useStoreValue(hourStore)
  const [playing, setPlaying] = useState(false)

  useEffect(() => {
    if (!playing) return
    const id = window.setInterval(() => {
      hourStore.set(hourStore.get() >= HOURS ? 0 : hourStore.get() + 1)
    }, PLAY_STEP_MS)
    return () => window.clearInterval(id)
  }, [playing, hourStore])

  const at = new Date(startHour.getTime() + hour * 3_600_000)
  const current = METRICS.find((m) => m.key === metric) ?? METRICS[0]

  return (
    <section className="forecast-panel" aria-label="Weather forecast heatmap">
      <div className="forecast-panel__top">
        <div className="segmented segmented--compact" role="radiogroup" aria-label="Heatmap layer">
          {METRICS.map((m) => (
            <button
              key={m.key}
              type="button"
              role="radio"
              aria-checked={metric === m.key}
              className={metric === m.key ? 'is-selected' : undefined}
              onClick={() => onMetricChange(m.key)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <p className="forecast-panel__time" aria-live="polite">
          <strong>{formatDateTime(at)}</strong> <span className="muted">· departure +{hour} h</span>
        </p>
      </div>

      <div className="forecast-panel__controls">
        <button
          type="button"
          className="button button--icon"
          onClick={() => setPlaying((p) => !p)}
          disabled={status !== 'ready'}
          aria-label={playing ? 'Pause forecast animation' : 'Play forecast animation'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <input
          type="range"
          min={0}
          max={HOURS}
          step={1}
          value={hour}
          onChange={(e) => {
            setPlaying(false)
            hourStore.set(Number(e.target.value))
          }}
          aria-label="Forecast hour after departure"
          aria-valuetext={`${formatDateTime(at)}, departure plus ${hour} hours`}
        />
      </div>

      <div className="forecast-panel__legend">
        <span className="heat-legend" aria-hidden="true">
          {HEAT_LEGEND_STOPS.map((c) => (
            <span key={c} style={{ background: c }} />
          ))}
        </span>
        <span className="muted small">
          {status === 'loading'
            ? 'Loading corridor forecast…'
            : status === 'error'
              ? 'Heatmap unavailable'
              : `${current.legend}. Darker = higher.`}
          {partial && ' Some areas have no data.'}
        </span>
      </div>
    </section>
  )
}
