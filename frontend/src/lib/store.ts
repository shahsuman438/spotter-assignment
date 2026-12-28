import { useSyncExternalStore } from 'react'

/**
 * A tiny observable value. The forecast hour lives here instead of React state, so
 * scrubbing the slider only re-renders the components that read it (the label and the
 * truck marker); the heatmap subscribes imperatively and never re-renders at all.
 */
export interface Store<T> {
  get: () => T
  set: (value: T) => void
  subscribe: (listener: () => void) => () => void
}

export function createStore<T>(initial: T): Store<T> {
  let value = initial
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set: (next) => {
      if (Object.is(next, value)) return
      value = next
      listeners.forEach((l) => l())
    },
    subscribe: (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

export function useStoreValue<T>(store: Store<T>): T {
  return useSyncExternalStore(store.subscribe, store.get)
}
