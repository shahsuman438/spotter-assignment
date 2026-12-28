import type { FeatureCollection, LineString, Point } from 'geojson'
import type { MapLayerMouseEvent } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import maplibregl from '../../lib/maplibre.ts'
import { useEffect, useMemo, useRef, useState } from 'react'
import Map, { Layer, Marker, NavigationControl, ScaleControl, Source } from 'react-map-gl/maplibre'
import type { MapRef } from 'react-map-gl/maplibre'
import type { HeatmapMetricKey, TripPlan } from '../../api/types.ts'
import type { DecodedHeatmap } from '../../lib/heatmap.ts'
import type { Store } from '../../lib/store.ts'
import { CheckpointPopup } from './CheckpointPopup.tsx'
import { HeatmapController } from './HeatmapController.tsx'
import {
  CHECKPOINT_SOURCE,
  checkpointLayer,
  HEATMAP_SOURCE,
  heatmapLayer,
  ROUTE_SOURCE,
  routeCasingLayer,
  routeLineLayer,
} from './layers.ts'
import { TruckMarker } from './TruckMarker.tsx'

// OpenFreeMap: free vector tiles, no API key. A muted basemap keeps the data in front.
const MAP_STYLE_URL = import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron'
const CONTINENTAL_US = { longitude: -98.5, latitude: 39.5, zoom: 3.5 }
const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }
const INTERACTIVE_LAYERS = ['checkpoints', 'route-lines']
const HIT_PX = 7

interface Props {
  plan: TripPlan | null
  selectedId: string | null
  onSelectRoute: (routeId: string) => void
  heatmap: DecodedHeatmap | null
  metric: HeatmapMetricKey
  hourStore: Store<number>
  startHour: Date | null
}

interface CheckpointRef {
  routeId: string
  index: number
}

export function MapView({ plan, selectedId, onSelectRoute, heatmap, metric, hourStore, startHour }: Props) {
  const mapRef = useRef<MapRef>(null)
  const [hovered, setHovered] = useState<CheckpointRef | null>(null)
  const [pinned, setPinned] = useState<CheckpointRef | null>(null)
  const [cursor, setCursor] = useState('')
  const [pinnedFor, setPinnedFor] = useState(plan)

  // A new plan drops any pinned popup.
  if (pinnedFor !== plan) {
    setPinnedFor(plan)
    setPinned(null)
    setHovered(null)
  }

  const routesData = useMemo<FeatureCollection<LineString>>(() => {
    if (!plan) return EMPTY as FeatureCollection<LineString>
    return {
      type: 'FeatureCollection',
      features: plan.routes.map((r) => ({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: r.geometry },
        properties: { id: r.id, selected: r.id === selectedId },
      })),
    }
  }, [plan, selectedId])

  const checkpointsData = useMemo<FeatureCollection<Point>>(() => {
    if (!plan) return EMPTY as FeatureCollection<Point>
    return {
      type: 'FeatureCollection',
      features: plan.routes.flatMap((r) =>
        r.checkpoints.map((cp) => ({
          type: 'Feature' as const,
          geometry: { type: 'Point' as const, coordinates: [cp.lon, cp.lat] },
          properties: {
            routeId: r.id,
            index: cp.index,
            level: cp.level ?? 'unknown',
            selected: r.id === selectedId,
            rank: ['low', 'moderate', 'high', 'severe', 'no_travel'].indexOf(cp.level ?? 'low'),
          },
        })),
      ),
    }
  }, [plan, selectedId])

  // Fit the view to all routes when a new plan arrives.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !plan) return
    let [minX, minY, maxX, maxY] = [180, 90, -180, -90]
    for (const r of plan.routes)
      for (const [x, y] of r.geometry) {
        minX = Math.min(minX, x)
        minY = Math.min(minY, y)
        maxX = Math.max(maxX, x)
        maxY = Math.max(maxY, y)
      }
    map.fitBounds(
      [
        [minX, minY],
        [maxX, maxY],
      ],
      { padding: { top: 60, bottom: 160, left: 60, right: 60 }, duration: 800 },
    )
  }, [plan])

  const badgePositions = useMemo(
    () =>
      plan?.routes.map((r) => {
        // Place each badge at a different fraction along its route so badges don't stack.
        const frac = 0.35 + 0.15 * (r.id.charCodeAt(0) - 65)
        return { id: r.id, lngLat: r.geometry[Math.floor(frac * (r.geometry.length - 1))] }
      }) ?? [],
    [plan],
  )

  function featureRef(e: MapLayerMouseEvent): { checkpoint?: CheckpointRef; routeId?: string } {
    // Hit targets bigger than the marks: search a box around the cursor, prefer the nearest
    // checkpoint over the route line beneath it.
    const map = mapRef.current
    if (!map) return {}
    const { x, y } = e.point
    const box: [[number, number], [number, number]] = [
      [x - HIT_PX, y - HIT_PX],
      [x + HIT_PX, y + HIT_PX],
    ]
    const checkpoints = map.queryRenderedFeatures(box, { layers: ['checkpoints'] })
    if (checkpoints.length > 0) {
      const dist = (f: (typeof checkpoints)[number]) => {
        const [lon, lat] = (f.geometry as Point).coordinates
        const p = map.project([lon, lat])
        // Selected-route checkpoints win ties against faded alternatives.
        return Math.hypot(p.x - x, p.y - y) - (f.properties.selected ? 4 : 0)
      }
      const nearest = checkpoints.reduce((a, b) => (dist(b) < dist(a) ? b : a))
      return {
        checkpoint: { routeId: String(nearest.properties.routeId), index: Number(nearest.properties.index) },
      }
    }
    const line = map.queryRenderedFeatures(box, { layers: ['route-lines'] })[0]
    return line ? { routeId: String(line.properties.id) } : {}
  }

  const shown = pinned ?? hovered
  const shownRoute = shown ? plan?.routes.find((r) => r.id === shown.routeId) : undefined
  const shownCheckpoint = shown ? shownRoute?.checkpoints[shown.index] : undefined
  const selectedRoute = plan?.routes.find((r) => r.id === selectedId)

  return (
    <Map
      ref={mapRef}
      mapLib={maplibregl}
      initialViewState={CONTINENTAL_US}
      mapStyle={MAP_STYLE_URL}
      style={{ width: '100%', height: '100%' }}
      interactiveLayerIds={INTERACTIVE_LAYERS}
      cursor={cursor}
      onMouseMove={(e) => {
        const { checkpoint, routeId } = featureRef(e)
        setCursor(checkpoint || routeId ? 'pointer' : '')
        setHovered((prev) =>
          checkpoint && prev?.routeId === checkpoint.routeId && prev.index === checkpoint.index
            ? prev
            : (checkpoint ?? null),
        )
      }}
      onMouseLeave={() => {
        setHovered(null)
        setCursor('')
      }}
      onClick={(e) => {
        const { checkpoint, routeId } = featureRef(e)
        if (checkpoint) {
          setPinned(checkpoint)
          onSelectRoute(checkpoint.routeId)
        } else if (routeId) onSelectRoute(routeId)
        else setPinned(null)
      }}
    >
      <NavigationControl position="top-right" />
      <ScaleControl unit="imperial" position="bottom-right" />

      {/* Sources always exist (empty when idle) so layer order is fixed: heatmap < routes < checkpoints. */}
      <Source id={HEATMAP_SOURCE} type="geojson" data={EMPTY}>
        <Layer {...heatmapLayer(heatmap?.spacingDeg ?? 0.3)} />
      </Source>
      <Source id={ROUTE_SOURCE} type="geojson" data={routesData}>
        <Layer {...routeCasingLayer} />
        <Layer {...routeLineLayer} />
      </Source>
      <Source id={CHECKPOINT_SOURCE} type="geojson" data={checkpointsData}>
        <Layer {...checkpointLayer} />
      </Source>

      <HeatmapController heatmap={heatmap} metric={metric} hourStore={hourStore} />

      {badgePositions.map(({ id, lngLat }) => (
        <Marker key={id} longitude={lngLat[0]} latitude={lngLat[1]} anchor="center">
          <button
            type="button"
            className={`route-badge route-badge--map${id === selectedId ? ' is-selected' : ''}${id === plan?.recommended_route_id ? ' is-recommended' : ''}`}
            onClick={() => onSelectRoute(id)}
            aria-label={`Select route ${id}`}
          >
            {id}
          </button>
        </Marker>
      ))}

      {plan && selectedRoute && startHour && (
        <TruckMarker
          route={selectedRoute}
          departure={new Date(plan.departure_time)}
          startHour={startHour}
          hourStore={hourStore}
        />
      )}

      {shown && shownRoute && shownCheckpoint && (
        <CheckpointPopup
          route={shownRoute}
          checkpoint={shownCheckpoint}
          pinned={pinned !== null}
          onClose={() => setPinned(null)}
        />
      )}
    </Map>
  )
}
