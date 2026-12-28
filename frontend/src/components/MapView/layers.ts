import type { LayerProps } from 'react-map-gl/maplibre'
import type { ExpressionSpecification } from 'maplibre-gl'
import { RISK_COLOR, RISK_LEVELS, RISK_RADIUS, UNKNOWN_COLOR } from '../../lib/risk.ts'

/** Layer styles. Routes wear neutral inks; risk wears status colors; the heatmap a blue ramp. */

const INK_PRIMARY = '#191919'
const INK_SECONDARY = '#666666'
const SURFACE = '#ffffff'

export const ROUTE_SOURCE = 'routes'
export const CHECKPOINT_SOURCE = 'checkpoints'
export const HEATMAP_SOURCE = 'heatmap'

export const routeCasingLayer: LayerProps = {
  id: 'route-casing',
  type: 'line',
  source: ROUTE_SOURCE,
  layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['case', ['get', 'selected'], 1, 0] },
  paint: {
    'line-color': SURFACE,
    'line-width': ['case', ['get', 'selected'], 9, 6],
  },
}

export const routeLineLayer: LayerProps = {
  id: 'route-lines',
  type: 'line',
  source: ROUTE_SOURCE,
  layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['case', ['get', 'selected'], 1, 0] },
  paint: {
    'line-color': ['case', ['get', 'selected'], INK_PRIMARY, INK_SECONDARY],
    'line-width': ['case', ['get', 'selected'], 5, 3],
    'line-opacity': ['case', ['get', 'selected'], 1, 0.7],
  },
}

const levelColor: ExpressionSpecification = [
  'match',
  ['get', 'level'],
  ...RISK_LEVELS.flatMap((level) => [level, RISK_COLOR[level]]),
  UNKNOWN_COLOR,
] as unknown as ExpressionSpecification

const levelRadius: ExpressionSpecification = [
  'match',
  ['get', 'level'],
  ...RISK_LEVELS.flatMap((level) => [level, RISK_RADIUS[level]]),
  RISK_RADIUS.low,
] as unknown as ExpressionSpecification

export const checkpointLayer: LayerProps = {
  id: 'checkpoints',
  type: 'circle',
  source: CHECKPOINT_SOURCE,
  layout: { 'circle-sort-key': ['+', ['case', ['get', 'selected'], 10, 0], ['get', 'rank']] },
  paint: {
    'circle-color': levelColor,
    // Size grows with level (color-independent cue); other routes' checkpoints are smaller.
    'circle-radius': ['*', levelRadius, ['case', ['get', 'selected'], 1, 0.6]],
    'circle-opacity': ['case', ['get', 'selected'], 1, 0.55],
    // 2px surface ring separates overlapping markers and lifts them off the basemap.
    'circle-stroke-color': SURFACE,
    'circle-stroke-width': ['case', ['get', 'selected'], 2, 1],
  },
}

/** Blue sequential ramp (documented steps 100→700); zero density stays transparent. */
const HEAT_RAMP: ExpressionSpecification = [
  'interpolate',
  ['linear'],
  ['heatmap-density'],
  0,
  'rgba(204,227,253,0)',
  0.02,
  'rgba(204,227,253,0)',
  0.1,
  '#cce3fd',
  0.3,
  '#84b9f3',
  0.5,
  '#338ced',
  0.75,
  '#1b64be',
  1,
  '#0e3d7e',
]

/**
 * Heatmap whose kernel radius tracks the grid spacing on the ground at every zoom, so
 * neighbouring points blend into a continuous field instead of separate blobs.
 */
export function heatmapLayer(spacingDeg: number): LayerProps {
  const pxPerDegAtZ0 = 512 / 360 // MapLibre tiles are 512 px
  // ~1.4x the grid spacing: neighbouring kernels overlap into a continuous field.
  const r0 = Math.max(spacingDeg, 0.1) * pxPerDegAtZ0 * 1.4
  return {
    id: 'heatmap',
    type: 'heatmap',
    source: HEATMAP_SOURCE,
    maxzoom: 12,
    paint: {
      'heatmap-weight': ['get', 'v'],
      'heatmap-radius': ['interpolate', ['exponential', 2], ['zoom'], 0, r0, 10, r0 * 1024],
      'heatmap-intensity': 0.8,
      'heatmap-opacity': 0.7,
      'heatmap-color': HEAT_RAMP,
    },
  }
}

export const HEAT_LEGEND_STOPS = ['#cce3fd', '#84b9f3', '#338ced', '#1b64be', '#0e3d7e']
