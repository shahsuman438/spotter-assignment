import { useState } from 'react'
import { ApiError } from '../../api/client.ts'
import type { Place, PlanRequest, TripPlan } from '../../api/types.ts'
import { toDateTimeLocal } from '../../lib/format.ts'
import { LocationInput } from './LocationInput.tsx'
import { MAX_LOAD_LB, validate, type Errors } from './validation.ts'

const INTERVALS = [10, 25, 50] as const
const EXAMPLE: { origin: Place; destination: Place } = {
  origin: { label: 'Chicago, IL, USA', lat: 41.87897, lon: -87.66063 },
  destination: { label: 'Denver, CO, USA', lat: 39.74001, lon: -104.99202 },
}

function defaultDeparture(): string {
  const d = new Date(Date.now() + 60 * 60_000)
  d.setMinutes(d.getMinutes() < 30 ? 30 : 60, 0, 0)
  return toDateTimeLocal(d)
}

type Interval = (typeof INTERVALS)[number]

interface Props {
  onSubmit: (req: PlanRequest) => void
  pending: boolean
  error: Error | null
  /** Inputs of a trip opened from a shared link; the form starts from them. */
  initial?: Pick<
    TripPlan,
    'origin' | 'destination' | 'departure_time' | 'load_weight_lb' | 'sample_interval_mi'
  > | null
}

function isInterval(n: number): n is Interval {
  return (INTERVALS as readonly number[]).includes(n)
}

export function TripForm({ onSubmit, pending, error, initial }: Props) {
  const [origin, setOrigin] = useState<Place | null>(initial?.origin ?? null)
  const [destination, setDestination] = useState<Place | null>(initial?.destination ?? null)
  const [departure, setDeparture] = useState(() =>
    initial ? toDateTimeLocal(new Date(initial.departure_time)) : defaultDeparture(),
  )
  const [load, setLoad] = useState(String(initial?.load_weight_lb ?? 42000))
  const [interval, setSampleInterval] = useState<Interval>(
    initial && isInterval(initial.sample_interval_mi) ? initial.sample_interval_mi : 25,
  )
  const [errors, setErrors] = useState<Errors>({})

  const serverField = error instanceof ApiError ? error.field?.split('.')[0] : undefined
  const fieldError = (name: keyof Errors) =>
    errors[name] ?? (serverField === name ? (error as ApiError).message : undefined)

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const found = validate({ origin, destination, departure, load })
    setErrors(found)
    if (Object.keys(found).length > 0 || !origin || !destination) return
    onSubmit({
      origin,
      destination,
      departure_time: new Date(departure).toISOString(),
      load_weight_lb: Number(load),
      sample_interval_mi: interval,
    })
  }

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <LocationInput label="Origin" value={origin} onChange={setOrigin} error={fieldError('origin')} />
      <LocationInput
        label="Destination"
        value={destination}
        onChange={setDestination}
        error={fieldError('destination')}
      />

      <div className="trip-form__row">
        <div className="field">
          <label htmlFor="departure">Departure</label>
          <input
            id="departure"
            type="datetime-local"
            value={departure}
            onChange={(e) => setDeparture(e.target.value)}
            aria-invalid={Boolean(fieldError('departure_time'))}
          />
          {fieldError('departure_time') && <p className="field__error">{fieldError('departure_time')}</p>}
        </div>
        <div className="field">
          <label htmlFor="load">Load weight (lb)</label>
          <input
            id="load"
            type="number"
            inputMode="numeric"
            min={1}
            max={MAX_LOAD_LB}
            step={1000}
            value={load}
            onChange={(e) => setLoad(e.target.value)}
            aria-invalid={Boolean(fieldError('load_weight_lb'))}
          />
          {fieldError('load_weight_lb') && <p className="field__error">{fieldError('load_weight_lb')}</p>}
        </div>
      </div>

      <fieldset className="field segmented">
        <legend>Weather check every</legend>
        {INTERVALS.map((mi) => (
          <label key={mi} className={interval === mi ? 'is-selected' : undefined}>
            <input
              type="radio"
              name="interval"
              value={mi}
              checked={interval === mi}
              onChange={() => setSampleInterval(mi)}
            />
            {mi} mi
          </label>
        ))}
      </fieldset>

      {error && !serverField && (
        <p className="form-error" role="alert">
          {error.message}
        </p>
      )}

      <div className="trip-form__actions">
        <button type="submit" className="button button--primary" disabled={pending}>
          {pending ? 'Planning routes…' : 'Plan routes'}
        </button>
        <button
          type="button"
          className="button button--ghost"
          onClick={() => {
            setOrigin(EXAMPLE.origin)
            setDestination(EXAMPLE.destination)
            setErrors({})
          }}
        >
          Use example
        </button>
      </div>
    </form>
  )
}
