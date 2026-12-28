import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { useHeatmap, usePlanTrip, useTrip } from './api/trips.ts'
import type { HeatmapMetricKey, TripPlan } from './api/types.ts'
import { ForecastSlider } from './components/ForecastSlider/ForecastSlider.tsx'
import { HealthBadge } from './components/HealthBadge.tsx'
import { Legend } from './components/Legend/Legend.tsx'
import { RouteList } from './components/RouteList/RouteList.tsx'
import { TripForm } from './components/TripForm/TripForm.tsx'
import { decodeHeatmap } from './lib/heatmap.ts'
import { createStore } from './lib/store.ts'

// MapLibre is ~1 MB: load it in its own chunk so the form is usable immediately.
const MapView = lazy(() => import('./components/MapView/MapView.tsx').then((m) => ({ default: m.MapView })))

function tripIdFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get('trip')
}

function floorToHour(iso: string): Date {
  const d = new Date(iso)
  d.setUTCMinutes(0, 0, 0)
  return d
}

export default function App() {
  const planTrip = usePlanTrip()
  const [sharedTripId] = useState(tripIdFromUrl)
  const sharedTrip = useTrip(planTrip.data ? null : sharedTripId)
  const plan: TripPlan | null = planTrip.data ?? sharedTrip.data ?? null
  // The form starts from the shared trip's inputs. Kept once set, so planning a new
  // trip (which disables the shared-trip query) doesn't reset what the user typed.
  const [formSeed, setFormSeed] = useState<TripPlan | null>(null)
  if (sharedTrip.data && !formSeed) setFormSeed(sharedTrip.data)

  const [selection, setSelection] = useState<{ tripId: string; routeId: string } | null>(null)
  const selectedId =
    plan && selection?.tripId === plan.trip_id ? selection.routeId : (plan?.recommended_route_id ?? null)

  const [metric, setMetric] = useState<HeatmapMetricKey>('risk')
  const [hourStore] = useState(() => createStore(0))
  const tripId = plan?.trip_id
  // A new plan starts the slider at departure.
  useEffect(() => hourStore.set(0), [tripId, hourStore])

  const heatmapQuery = useHeatmap(plan?.trip_id ?? null)
  const heatmap = useMemo(
    () => (heatmapQuery.data ? decodeHeatmap(heatmapQuery.data) : null),
    [heatmapQuery.data],
  )
  const startHour = useMemo(() => (plan ? floorToHour(plan.departure_time) : null), [plan])

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="sidebar__header">
          <h1>Weather-Aware Truck Routing</h1>
          <HealthBadge />
        </header>

        <TripForm
          key={formSeed?.trip_id ?? 'new'}
          initial={formSeed}
          pending={planTrip.isPending}
          error={planTrip.error}
          onSubmit={(req) =>
            planTrip.mutate(req, {
              onSuccess: (data) => {
                const url = new URL(window.location.href)
                url.searchParams.set('trip', data.trip_id)
                window.history.replaceState(null, '', url)
              },
            })
          }
        />

        {planTrip.isPending && <RouteListSkeleton />}
        {!planTrip.isPending && plan && selectedId && (
          <RouteList
            plan={plan}
            selectedId={selectedId}
            onSelect={(routeId) => setSelection({ tripId: plan.trip_id, routeId })}
          />
        )}
        {!planTrip.isPending && !plan && (
          <p className="empty-state">
            {sharedTrip.isLoading
              ? 'Loading shared trip…'
              : 'Enter a trip to compare three routes by forecast weather risk at the time the truck reaches each checkpoint.'}
          </p>
        )}
      </aside>

      <main className="map-area">
        <Suspense fallback={<div className="map-loading">Loading map…</div>}>
          <MapView
            plan={plan}
            selectedId={selectedId}
            onSelectRoute={(routeId) => plan && setSelection({ tripId: plan.trip_id, routeId })}
            heatmap={heatmap}
            metric={metric}
            hourStore={hourStore}
            startHour={startHour}
          />
        </Suspense>
        {plan && <Legend />}
        {plan && startHour && (
          <ForecastSlider
            hourStore={hourStore}
            startHour={startHour}
            metric={metric}
            onMetricChange={setMetric}
            status={heatmapQuery.isError ? 'error' : heatmap ? 'ready' : 'loading'}
            partial={heatmapQuery.data?.partial ?? false}
          />
        )}
      </main>
    </div>
  )
}

function RouteListSkeleton() {
  return (
    <div className="route-list" aria-busy="true" aria-label="Planning routes">
      {[0, 1, 2].map((i) => (
        <div key={i} className="route-card route-card--skeleton" />
      ))}
    </div>
  )
}
