import type { Heatmap, HeatmapMetricKey } from '../api/types.ts'

export interface DecodedHeatmap {
  start: Date
  hours: number
  spacingDeg: number
  points: [number, number][]
  missing: number
  metrics: Record<HeatmapMetricKey, { bytes: Uint8Array; perUnit: number; displayMax: number; unit: string }>
}

function decodeBase64(data: string): Uint8Array {
  const bin = atob(data)
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

/** Decode once per trip; frames are then read straight out of the byte arrays. */
export function decodeHeatmap(h: Heatmap): DecodedHeatmap {
  const metrics = {} as DecodedHeatmap['metrics']
  for (const key of Object.keys(h.metrics) as HeatmapMetricKey[]) {
    const m = h.metrics[key]
    metrics[key] = {
      bytes: decodeBase64(m.data),
      perUnit: m.per_unit,
      displayMax: m.display_max,
      unit: m.unit,
    }
  }
  return {
    start: new Date(h.start_hour),
    hours: h.hours,
    spacingDeg: h.spacing_deg,
    points: h.points,
    missing: h.missing_value,
    metrics,
  }
}

/**
 * Normalized 0..1 intensities for one frame, written into `out` (reused across frames
 * so scrubbing allocates nothing). Missing data reads as 0.
 */
export function frameWeights(
  hm: DecodedHeatmap,
  metric: HeatmapMetricKey,
  hour: number,
  out: Float32Array,
): Float32Array {
  const { bytes, perUnit, displayMax } = hm.metrics[metric]
  const n = hm.points.length
  const base = hour * n
  const scale = 1 / (perUnit * displayMax)
  for (let i = 0; i < n; i++) {
    const b = bytes[base + i]
    out[i] = b === hm.missing ? 0 : Math.min(1, b * scale)
  }
  return out
}
