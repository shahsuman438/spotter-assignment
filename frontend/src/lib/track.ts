import type { Route } from '../api/types.ts'

export type TruckState = 'not_departed' | 'en_route' | 'arrived'

/** Truck position on a route `offsetS` seconds after departure (linear between vertices). */
export function positionAt(route: Route, offsetS: number): { lngLat: [number, number]; state: TruckState } {
  const { geometry, vertex_offsets_s: times } = route
  if (offsetS <= 0) return { lngLat: geometry[0], state: offsetS < 0 ? 'not_departed' : 'en_route' }
  const last = times.length - 1
  if (offsetS >= times[last]) return { lngLat: geometry[last], state: 'arrived' }

  // Binary search for the first vertex reached after offsetS.
  let lo = 0
  let hi = last
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] < offsetS) lo = mid + 1
    else hi = mid
  }
  const t0 = times[lo - 1]
  const t1 = times[lo]
  const f = t1 === t0 ? 1 : (offsetS - t0) / (t1 - t0)
  const [x0, y0] = geometry[lo - 1]
  const [x1, y1] = geometry[lo]
  return { lngLat: [x0 + f * (x1 - x0), y0 + f * (y1 - y0)], state: 'en_route' }
}
