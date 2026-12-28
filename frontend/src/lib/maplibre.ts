import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

/**
 * MapLibre 6 locates its web worker relative to its own module URL. Vite's dependency
 * pre-bundling (dev) and asset hashing (build) both move the library away from that
 * file, so the worker failed to load. Pointing MapLibre at an explicitly imported
 * worker asset works in both (the worker file is self-contained).
 *
 * Pass this instance to <Map mapLib> so the configured module is the one the map uses,
 * rather than react-map-gl's own lazy import.
 */
maplibregl.setWorkerUrl(workerUrl)

export default maplibregl
