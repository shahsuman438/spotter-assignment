import { describe, expect, it } from 'vitest'
import type { Heatmap, Route } from '../api/types.ts'
import { formatDuration } from './format.ts'
import { decodeHeatmap, frameWeights } from './heatmap.ts'
import { createStore } from './store.ts'
import { positionAt } from './track.ts'

function route(): Route {
  return {
    id: 'A',
    label: 'Test',
    is_generated_alternative: false,
    geometry: [
      [0, 0],
      [1, 0],
      [1, 2],
    ],
    vertex_offsets_s: [0, 100, 300],
    distance_mi: 1,
    duration_s: 300,
    arrival_time: '',
    summary: {
      level_miles: { low: 1, moderate: 0, high: 0, severe: 0, no_travel: 0 },
      unknown_miles: 0,
      avg_risk_score: 0,
      max_level: 'low',
      rank: 1,
    },
    checkpoints: [],
  }
}

describe('positionAt', () => {
  it('interpolates between vertices using per-vertex times', () => {
    expect(positionAt(route(), 50)).toEqual({ lngLat: [0.5, 0], state: 'en_route' })
    expect(positionAt(route(), 200)).toEqual({ lngLat: [1, 1], state: 'en_route' })
  })

  it('clamps before departure and after arrival', () => {
    expect(positionAt(route(), -10)).toEqual({ lngLat: [0, 0], state: 'not_departed' })
    expect(positionAt(route(), 999)).toEqual({ lngLat: [1, 2], state: 'arrived' })
  })
})

describe('heatmap decoding', () => {
  // 2 points x 2 frames (hours = 1). Risk bytes: frame0 [0, 4], frame1 [2, 255 (missing)].
  const bytes = new Uint8Array([0, 4, 2, 255])
  const raw: Heatmap = {
    start_hour: '2026-12-17T08:00:00+00:00',
    hours: 1,
    spacing_deg: 0.3,
    points: [
      [-90, 40],
      [-91, 40],
    ],
    missing_value: 255,
    partial: false,
    metrics: {
      risk: { unit: 'level', per_unit: 1, display_max: 4, data: btoa(String.fromCharCode(...bytes)) },
      wind: { unit: 'mph', per_unit: 1, display_max: 60, data: btoa(String.fromCharCode(120, 30, 0, 0)) },
      rain: { unit: 'in/hr', per_unit: 100, display_max: 1, data: btoa('\0\0\0\0') },
      snow: { unit: 'in/hr', per_unit: 50, display_max: 3, data: btoa('\0\0\0\0') },
    },
  }

  it('normalizes a frame to 0..1 and treats missing as 0', () => {
    const hm = decodeHeatmap(raw)
    const out = new Float32Array(2)
    expect(Array.from(frameWeights(hm, 'risk', 0, out))).toEqual([0, 1])
    expect(Array.from(frameWeights(hm, 'risk', 1, out))).toEqual([0.5, 0])
  })

  it('clamps values above the display max', () => {
    const hm = decodeHeatmap(raw)
    expect(Array.from(frameWeights(hm, 'wind', 0, new Float32Array(2)))).toEqual([1, 0.5])
  })
})

describe('formatDuration', () => {
  it.each([
    [59 * 60, '59m'],
    [3600, '1h 00m'],
    [19 * 3600 + 7 * 60, '19h 07m'],
  ])('%i s → %s', (seconds, expected) => {
    expect(formatDuration(seconds)).toBe(expected)
  })
})

describe('createStore', () => {
  it('notifies subscribers only on change', () => {
    const store = createStore(0)
    let calls = 0
    const unsubscribe = store.subscribe(() => calls++)
    store.set(1)
    store.set(1)
    unsubscribe()
    store.set(2)
    expect(calls).toBe(1)
    expect(store.get()).toBe(2)
  })
})
