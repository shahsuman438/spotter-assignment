import type { Place } from '../../api/types.ts'

/** Mirrors the backend's PlanRequestSerializer so most mistakes never reach the server. */
export const MAX_LOAD_LB = 80_000
export const FORECAST_DAYS = 15

export type Errors = Partial<Record<'origin' | 'destination' | 'departure_time' | 'load_weight_lb', string>>

export function validate(
  form: { origin: Place | null; destination: Place | null; departure: string; load: string },
  now: number = Date.now(),
): Errors {
  const errors: Errors = {}
  if (!form.origin) errors.origin = 'Choose an origin from the suggestions.'
  if (!form.destination) errors.destination = 'Choose a destination from the suggestions.'
  if (
    form.origin &&
    form.destination &&
    form.origin.lat === form.destination.lat &&
    form.origin.lon === form.destination.lon
  ) {
    errors.destination = 'Destination must differ from the origin.'
  }

  const dep = new Date(form.departure).getTime()
  if (!form.departure || Number.isNaN(dep)) errors.departure_time = 'Enter a departure time.'
  else if (dep < now - 5 * 60_000) errors.departure_time = 'Departure is in the past.'
  else if (dep > now + FORECAST_DAYS * 86_400_000)
    errors.departure_time = `Forecasts only cover the next ${FORECAST_DAYS} days.`

  const load = Number(form.load)
  if (!form.load || !Number.isInteger(load) || load < 1 || load > MAX_LOAD_LB)
    errors.load_weight_lb = `Enter a whole number from 1 to ${MAX_LOAD_LB.toLocaleString()}.`
  return errors
}
