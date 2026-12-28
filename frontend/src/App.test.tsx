import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import type { TripPlan } from './api/types.ts'
import { renderWithQuery } from './test/render.tsx'

// MapLibre needs WebGL, which jsdom doesn't provide.
vi.mock('./components/MapView/MapView.tsx', () => ({
  MapView: () => <div data-testid="map" />,
}))

function mockFetchJson(status: number, body: unknown) {
  return vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValue(
      new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }),
    )
}

const SHARED: TripPlan = {
  trip_id: 'shared-1',
  recommended_route_id: 'A',
  recommendation_reason: 'Via I-80 is the only route.',
  departure_time: '2030-01-02T15:00:00Z',
  load_weight_lb: 31000,
  sample_interval_mi: 10,
  origin: { label: 'Chicago, IL, USA', lat: 41.88, lon: -87.66 },
  destination: { label: 'Denver, CO, USA', lat: 39.74, lon: -104.99 },
  routes: [
    {
      id: 'A',
      label: 'Via I-80',
      is_generated_alternative: false,
      geometry: [
        [-87.66, 41.88],
        [-104.99, 39.74],
      ],
      vertex_offsets_s: [0, 3600],
      distance_mi: 1000,
      duration_s: 3600,
      arrival_time: '2030-01-02T16:00:00Z',
      summary: {
        level_miles: { low: 1000, moderate: 0, high: 0, severe: 0, no_travel: 0 },
        unknown_miles: 0,
        avg_risk_score: 0,
        max_level: 'low',
        rank: 1,
      },
      checkpoints: [],
    },
  ],
  warnings: [],
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.restoreAllMocks()
  window.history.replaceState(null, '', '/')
})

describe('App', () => {
  it('renders the shell and the lazily loaded map', async () => {
    mockFetchJson(200, { status: 'ok', db: 'ok', cache: 'ok' })
    renderWithQuery(<App />)

    expect(screen.getByRole('heading', { name: /weather-aware truck routing/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Plan routes' })).toBeInTheDocument()
    expect(await screen.findByTestId('map')).toBeInTheDocument()
  })

  it('shows API online when the backend is healthy', async () => {
    const fetchSpy = mockFetchJson(200, { status: 'ok', db: 'ok', cache: 'ok' })
    renderWithQuery(<App />)

    expect(await screen.findByText('API online')).toBeInTheDocument()
    expect(fetchSpy).toHaveBeenCalledWith('/api/health/', expect.any(Object))
  })

  it('shows API unavailable when the backend is degraded', async () => {
    mockFetchJson(503, { status: 'degraded', db: 'ok', cache: 'error' })
    renderWithQuery(<App />)

    expect(await screen.findByText('API unavailable')).toBeInTheDocument()
  })

  it('opens a shared trip link with its routes and inputs filled in', async () => {
    window.history.replaceState(null, '', '/?trip=shared-1')
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('/heatmap/')) return new Promise<Response>(() => {}) // stays loading
      if (url.includes('/api/trips/shared-1/')) return json(200, SHARED)
      return json(200, { status: 'ok', db: 'ok', cache: 'ok' })
    })
    renderWithQuery(<App />)

    expect(await screen.findByText('Via I-80 is the only route.')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Origin' })).toHaveValue('Chicago, IL, USA')
    expect(screen.getByRole('combobox', { name: 'Destination' })).toHaveValue('Denver, CO, USA')
    expect(screen.getByLabelText('Load weight (lb)')).toHaveValue(31000)
    expect(screen.getByRole('radio', { name: '10 mi' })).toBeChecked()
  })
})
