const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: 'numeric',
  minute: '2-digit',
  timeZoneName: 'short',
})

const shortTimeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: 'numeric',
  minute: '2-digit',
})

/** "Thu 8:40 AM CST" in the viewer's local time zone. */
export function formatDateTime(iso: string | Date, withZone = true): string {
  const d = typeof iso === 'string' ? new Date(iso) : iso
  return (withZone ? timeFormat : shortTimeFormat).format(d)
}

/** 69300 → "19h 15m" */
export function formatDuration(seconds: number): string {
  const total = Math.round(seconds / 60)
  const h = Math.floor(total / 60)
  const m = total % 60
  return h > 0 ? `${h}h ${String(m).padStart(2, '0')}m` : `${m}m`
}

export function formatMiles(miles: number): string {
  return `${miles.toLocaleString(undefined, { maximumFractionDigits: miles < 10 ? 1 : 0 })} mi`
}

export function formatLb(lb: number): string {
  return `${lb.toLocaleString()} lb`
}

/** Value for an <input type="datetime-local"> in local time. */
export function toDateTimeLocal(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}
