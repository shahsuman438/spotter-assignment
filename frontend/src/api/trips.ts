import { useMutation, useQuery } from '@tanstack/react-query'
import { apiFetch } from './client.ts'
import type { Heatmap, Place, PlanRequest, TripPlan } from './types.ts'

export function usePlanTrip() {
  return useMutation({
    mutationFn: (body: PlanRequest) =>
      apiFetch<TripPlan>('/api/trips/plan/', { method: 'POST', body: JSON.stringify(body) }),
  })
}

/** A stored plan, e.g. when opening a shared `?trip=<id>` link. */
export function useTrip(tripId: string | null) {
  return useQuery({
    queryKey: ['trip', tripId],
    queryFn: () => apiFetch<TripPlan>(`/api/trips/${tripId}/`),
    enabled: tripId !== null,
    staleTime: Infinity,
  })
}

/** Corridor heatmap: fetched once per trip; frames are switched locally, never refetched. */
export function useHeatmap(tripId: string | null) {
  return useQuery({
    queryKey: ['heatmap', tripId],
    queryFn: () => apiFetch<Heatmap>(`/api/trips/${tripId}/heatmap/`),
    enabled: tripId !== null,
    staleTime: Infinity,
    gcTime: 10 * 60_000,
  })
}

export function useGeocode(query: string) {
  const q = query.trim()
  return useQuery({
    queryKey: ['geocode', q.toLowerCase()],
    queryFn: () => apiFetch<Place[]>(`/api/geocode/?q=${encodeURIComponent(q)}`),
    enabled: q.length >= 3,
    staleTime: 60 * 60_000,
  })
}
