import { act, fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Route, TripPlan } from '../api/types.ts'
import { createStore } from '../lib/store.ts'
import { renderWithQuery } from '../test/render.tsx'
import { ForecastSlider } from './ForecastSlider/ForecastSlider.tsx'
import { RouteList } from './RouteList/RouteList.tsx'
import { TripForm } from './TripForm/TripForm.tsx'
import { validate } from './TripForm/validation.ts'

const NOW = Date.parse('2026-12-17T12:00:00Z')
const CHI = { label: 'Chicago', lat: 41.8, lon: -87.6 }
const DEN = { label: 'Denver', lat: 39.7, lon: -105 }

describe('validate', () => {
  const ok = { origin: CHI, destination: DEN, departure: '2026-12-17T14:00', load: '42000' }

  it('accepts a valid trip', () => {
    expect(validate(ok, Date.parse('2026-12-17T10:00'))).toEqual({})
  })

  it.each([
    [{ origin: null }, 'origin'],
    [{ destination: CHI }, 'destination'],
    [{ load: '80001' }, 'load_weight_lb'],
    [{ load: '12.5' }, 'load_weight_lb'],
    [{ departure: '2026-12-01T00:00' }, 'departure_time'],
    [{ departure: '2027-01-30T00:00' }, 'departure_time'],
  ])('rejects %o', (override, field) => {
    expect(validate({ ...ok, ...override }, NOW)).toHaveProperty(field)
  })
})

describe('TripForm', () => {
  it('shows errors and does not submit an incomplete form', () => {
    const onSubmit = vi.fn()
    renderWithQuery(<TripForm onSubmit={onSubmit} pending={false} error={null} />)
    fireEvent.click(screen.getByRole('button', { name: 'Plan routes' }))
    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByText('Choose an origin from the suggestions.')).toBeInTheDocument()
  })

  it('submits the example trip as a plan request', () => {
    const onSubmit = vi.fn()
    renderWithQuery(<TripForm onSubmit={onSubmit} pending={false} error={null} />)
    fireEvent.click(screen.getByRole('button', { name: 'Use example' }))
    fireEvent.click(screen.getByRole('radio', { name: '50 mi' }))
    fireEvent.click(screen.getByRole('button', { name: 'Plan routes' }))

    expect(onSubmit).toHaveBeenCalledTimes(1)
    const req = onSubmit.mock.calls[0][0]
    expect(req.origin.label).toMatch(/Chicago/)
    expect(req.destination.label).toMatch(/Denver/)
    expect(req.load_weight_lb).toBe(42000)
    expect(req.sample_interval_mi).toBe(50)
    expect(new Date(req.departure_time).getTime()).toBeGreaterThan(Date.now())
  })
})

function makeRoute(
  id: string,
  rank: number,
  overrides: Partial<Route['summary']['level_miles']> = {},
): Route {
  return {
    id,
    label: `Via ${id}`,
    is_generated_alternative: id !== 'A',
    geometry: [
      [0, 0],
      [1, 1],
    ],
    vertex_offsets_s: [0, 3600],
    distance_mi: 100,
    duration_s: 3600 * rank,
    arrival_time: '2026-12-17T20:00:00Z',
    summary: {
      level_miles: { low: 100, moderate: 0, high: 0, severe: 0, no_travel: 0, ...overrides },
      unknown_miles: 0,
      avg_risk_score: 0.5,
      max_level: overrides.no_travel ? 'no_travel' : 'low',
      rank,
    },
    checkpoints: [],
  }
}

const PLAN: TripPlan = {
  trip_id: 't1',
  recommended_route_id: 'B',
  recommendation_reason: 'Via B has the fewest No Travel miles.',
  departure_time: '2026-12-17T08:00:00Z',
  load_weight_lb: 42000,
  sample_interval_mi: 25,
  origin: CHI,
  destination: DEN,
  routes: [makeRoute('A', 2, { low: 75, no_travel: 25 }), makeRoute('B', 1)],
  warnings: ['Only 2 distinct route(s) could be found for this trip.'],
}

describe('RouteList', () => {
  it('lists routes by rank with the recommendation, warnings and risk breakdown', () => {
    const onSelect = vi.fn()
    renderWithQuery(<RouteList plan={PLAN} selectedId="B" onSelect={onSelect} />)

    const cards = screen.getAllByRole('article')
    expect(within(cards[0]).getByText('Via B')).toBeInTheDocument()
    expect(within(cards[0]).getByText('Recommended')).toBeInTheDocument()
    expect(within(cards[1]).getByText(/Crosses No Travel conditions/)).toBeInTheDocument()
    expect(within(cards[1]).getByRole('img', { name: 'Low 75 mi, No Travel 25 mi' })).toBeInTheDocument()
    expect(screen.getByText(PLAN.recommendation_reason)).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('Only 2 distinct route(s)')

    fireEvent.click(within(cards[1]).getByRole('button', { name: /Route A/ }))
    expect(onSelect).toHaveBeenCalledWith('A')
  })
})

describe('ForecastSlider', () => {
  it('moves through forecast hours locally, without any network request', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const hourStore = createStore(0)
    renderWithQuery(
      <ForecastSlider
        hourStore={hourStore}
        startHour={new Date('2026-12-17T08:00:00Z')}
        metric="risk"
        onMetricChange={() => {}}
        status="ready"
        partial={false}
      />,
    )
    const slider = screen.getByRole('slider', { name: 'Forecast hour after departure' })
    fireEvent.change(slider, { target: { value: '30' } })

    expect(hourStore.get()).toBe(30)
    expect(screen.getByText(/departure \+30 h/)).toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('animates when playing', () => {
    vi.useFakeTimers()
    const hourStore = createStore(47)
    renderWithQuery(
      <ForecastSlider
        hourStore={hourStore}
        startHour={new Date('2026-12-17T08:00:00Z')}
        metric="wind"
        onMetricChange={() => {}}
        status="ready"
        partial
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Play forecast animation' }))
    act(() => vi.advanceTimersByTime(350))
    expect(hourStore.get()).toBe(48)
    act(() => vi.advanceTimersByTime(350))
    expect(hourStore.get()).toBe(0) // wraps around
    expect(screen.getByText(/Some areas have no data/)).toBeInTheDocument()
    vi.useRealTimers()
  })

  it('switches heatmap metric', () => {
    const onMetricChange = vi.fn()
    renderWithQuery(
      <ForecastSlider
        hourStore={createStore(0)}
        startHour={new Date('2026-12-17T08:00:00Z')}
        metric="risk"
        onMetricChange={onMetricChange}
        status="loading"
        partial={false}
      />,
    )
    fireEvent.click(screen.getByRole('radio', { name: 'Snow' }))
    expect(onMetricChange).toHaveBeenCalledWith('snow')
    expect(screen.getByRole('button', { name: 'Play forecast animation' })).toBeDisabled()
  })
})
