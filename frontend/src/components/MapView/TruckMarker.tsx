import { Marker } from 'react-map-gl/maplibre'
import type { Route } from '../../api/types.ts'
import type { Store } from '../../lib/store.ts'
import { useStoreValue } from '../../lib/store.ts'
import { positionAt } from '../../lib/track.ts'

interface Props {
  route: Route
  departure: Date
  startHour: Date
  hourStore: Store<number>
}

/** The truck's estimated position on the selected route at the slider's forecast hour. */
export function TruckMarker({ route, departure, startHour, hourStore }: Props) {
  const hour = useStoreValue(hourStore)
  const at = startHour.getTime() + hour * 3_600_000
  const { lngLat, state } = positionAt(route, (at - departure.getTime()) / 1000)
  const label =
    state === 'not_departed'
      ? 'Not departed yet'
      : state === 'arrived'
        ? 'Arrived'
        : 'Estimated truck position'
  return (
    <Marker longitude={lngLat[0]} latitude={lngLat[1]} anchor="center">
      <div className={`truck-marker truck-marker--${state}`} title={label} aria-label={label} role="img">
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path
            fill="currentColor"
            d="M3 6h11v9H3zM14 9h4l3 3v3h-7zM6.5 18.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm11 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"
          />
        </svg>
      </div>
    </Marker>
  )
}
