import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client.ts'

export interface HealthStatus {
  status: 'ok' | 'degraded'
  db: 'ok' | 'error'
  cache: 'ok' | 'error'
}

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => apiFetch<HealthStatus>('/api/health/'),
    refetchInterval: 30_000,
  })
}
