import { useHealth } from '../api/health.ts'

/** Small indicator proving the frontend → backend → Postgres/Redis chain is wired up. */
export function HealthBadge() {
  const { data, isPending, isError } = useHealth()

  let state: 'pending' | 'ok' | 'error' = 'pending'
  let label = 'Checking API…'
  if (!isPending) {
    const ok = !isError && data?.status === 'ok'
    state = ok ? 'ok' : 'error'
    label = ok ? 'API online' : 'API unavailable'
  }

  return (
    <span className={`health-badge health-badge--${state}`} role="status">
      {label}
    </span>
  )
}
