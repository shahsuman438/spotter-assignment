import type { RiskLevelKey } from '../api/types.ts'

/**
 * Risk levels in order. Colors are the fixed status palette (good → critical) plus the
 * primary ink for No Travel. Color is never the only cue: marker size grows with level,
 * and the level name is always shown as text (legend, popups, cards).
 */
export const RISK_LEVELS: readonly RiskLevelKey[] = ['low', 'moderate', 'high', 'severe', 'no_travel']

export const RISK_LABEL: Record<RiskLevelKey, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No Travel',
}

export const RISK_COLOR: Record<RiskLevelKey, string> = {
  low: '#0aac23', // status good
  moderate: '#fbb315', // status warning
  high: '#f18a59', // status serious
  severe: '#dc3c3d', // status critical
  no_travel: '#191919', // primary ink: beyond critical
}

/** Checkpoint marker radius (px): the secondary, color-independent encoding. */
export const RISK_RADIUS: Record<RiskLevelKey, number> = {
  low: 4,
  moderate: 5.5,
  high: 7,
  severe: 8.5,
  no_travel: 10,
}

export const UNKNOWN_COLOR = '#c2c2c2'
export const UNKNOWN_LABEL = 'Unknown'

export function riskLabel(level: RiskLevelKey | null): string {
  return level ? RISK_LABEL[level] : UNKNOWN_LABEL
}

export function riskColor(level: RiskLevelKey | null): string {
  return level ? RISK_COLOR[level] : UNKNOWN_COLOR
}
