import type { FeatureCollection, Point } from 'geojson'
import type { GeoJSONSource } from 'maplibre-gl'
import { useEffect } from 'react'
import { useMap } from 'react-map-gl/maplibre'
import type { HeatmapMetricKey } from '../../api/types.ts'
import { type DecodedHeatmap, frameWeights } from '../../lib/heatmap.ts'
import type { Store } from '../../lib/store.ts'
import { HEATMAP_SOURCE } from './layers.ts'

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

interface Props {
  heatmap: DecodedHeatmap | null
  metric: HeatmapMetricKey
  hourStore: Store<number>
}

/**
 * Drives the heatmap source imperatively. The point features are built once per
 * heatmap; a frame change only rewrites their `v` weights and calls setData, at most
 * once per animation frame. React never re-renders while the slider moves.
 */
export function HeatmapController({ heatmap, metric, hourStore }: Props) {
  const { current: mapRef } = useMap()

  useEffect(() => {
    const map = mapRef?.getMap()
    if (!map) return
    const source = () => map.getSource(HEATMAP_SOURCE) as GeoJSONSource | undefined

    if (!heatmap) {
      source()?.setData(EMPTY)
      return
    }

    const features = heatmap.points.map(
      (coordinates): FeatureCollection<Point, { v: number }>['features'][number] => ({
        type: 'Feature',
        geometry: { type: 'Point', coordinates },
        properties: { v: 0 },
      }),
    )
    const collection: FeatureCollection<Point, { v: number }> = { type: 'FeatureCollection', features }
    const weights = new Float32Array(features.length)
    let raf = 0

    const render = () => {
      raf = 0
      const src = source()
      if (!src) {
        map.once('idle', schedule)
        return
      }
      frameWeights(heatmap, metric, hourStore.get(), weights)
      for (let i = 0; i < features.length; i++) features[i].properties.v = weights[i]
      src.setData(collection)
    }
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(render)
    }

    schedule()
    const unsubscribe = hourStore.subscribe(schedule)
    return () => {
      unsubscribe()
      if (raf) cancelAnimationFrame(raf)
      map.off('idle', schedule)
    }
  }, [mapRef, heatmap, metric, hourStore])

  return null
}
