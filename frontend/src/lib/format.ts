/** Formatting used everywhere: EUR amounts and en-GB dates. Values come from the API; nothing is computed here. */

const eur0 = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })
const eur2 = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const eurCompact = new Intl.NumberFormat('en-GB', {
  style: 'currency',
  currency: 'EUR',
  notation: 'compact',
  maximumFractionDigits: 1,
})
const num = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 2 })
const numCompact = new Intl.NumberFormat('en-GB', { notation: 'compact', maximumFractionDigits: 1 })
const dateFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const dateTimeFmt = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: 'UTC',
})
const timeFmt = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'UTC' })

const DASH = '–'

function isNil(value: unknown): value is null | undefined | '' {
  return value === null || value === undefined || value === ''
}

/** EUR 1,234.50; whole amounts drop the cents. */
export function money(value: unknown, options: { cents?: boolean } = {}): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  const n = Number(value)
  const hasCents = options.cents ?? Math.abs(n % 1) > 0.004
  return hasCents ? eur2.format(n) : eur0.format(n)
}

export function moneyCompact(value: unknown): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  const n = Number(value)
  return Math.abs(n) >= 10000 ? eurCompact.format(n) : eur0.format(n)
}

export function number(value: unknown): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  return num.format(Number(value))
}

export function numberCompact(value: unknown): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  const n = Number(value)
  return Math.abs(n) >= 10000 ? numCompact.format(n) : num.format(n)
}

export function percent(value: unknown, digits = 1): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  return `${Number(value).toFixed(digits).replace(/\.0+$/, '')}%`
}

export function signedPercent(value: unknown): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  const n = Number(value)
  return `${n > 0 ? '+' : ''}${n.toFixed(1).replace(/\.0$/, '')}%`
}

function toDate(value: unknown): Date | null {
  if (isNil(value)) return null
  if (value instanceof Date) return value
  const text = String(value)
  const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text}T00:00:00Z` : text)
  return Number.isNaN(d.getTime()) ? null : d
}

/** 26 Nov 2026 */
export function date(value: unknown): string {
  const d = toDate(value)
  return d ? dateFmt.format(d) : DASH
}

/** 26 Nov 2026, 14:05 (UTC, as stored) */
export function dateTime(value: unknown): string {
  const d = toDate(value)
  return d ? dateTimeFmt.format(d) : DASH
}

export function time(value: unknown): string {
  const d = toDate(value)
  return d ? timeFmt.format(d) : DASH
}

/** 2026-10 -> Oct 2026 */
export function month(value: unknown): string {
  if (isNil(value)) return DASH
  const m = /^(\d{4})-(\d{2})$/.exec(String(value))
  if (!m) return String(value)
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1))
  return new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(d)
}

export function days(value: unknown): string {
  if (isNil(value) || Number.isNaN(Number(value))) return DASH
  const n = Number(value)
  return `${num.format(n)} ${n === 1 ? 'day' : 'days'}`
}

/** pending_approval -> Pending approval */
export function label(value: unknown): string {
  if (isNil(value)) return DASH
  const text = String(value).replace(/[_.]+/g, ' ').trim()
  if (!text) return DASH
  if (/^(ar|ap|po|pr|hr|it|vat|kpi|crm|sap|csv|xlsx)$/i.test(text)) return text.toUpperCase()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function fileSize(bytes: unknown): string {
  if (isNil(bytes)) return DASH
  const n = Number(bytes)
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export function duration(ms: unknown): string {
  if (isNil(ms)) return DASH
  const n = Number(ms)
  if (n < 1000) return `${Math.round(n)} ms`
  return `${(n / 1000).toFixed(1)} s`
}

export function initials(name: string | null | undefined): string {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : '')).toUpperCase()
}

/** Formats a value by the type the backend attached to it (agent tables, KPI tiles, record fields). */
export function byFormat(value: unknown, format?: string | null): string {
  if (isNil(value)) return DASH
  switch (format) {
    case 'currency':
      return money(value)
    case 'percent':
      return percent(value)
    case 'number':
      return number(value)
    case 'days':
      return days(value)
    case 'date':
      return date(value)
    case 'status':
      return label(value)
    default:
      if (typeof value === 'boolean') return value ? 'Yes' : 'No'
      if (typeof value === 'number') return number(value)
      if (Array.isArray(value)) return value.map((x) => String(x)).join(', ')
      if (typeof value === 'object') return JSON.stringify(value)
      // A bare ISO day from the server is shown the way every other date is.
      if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return date(value)
      return String(value)
  }
}

export type Tone = 'neutral' | 'ok' | 'warn' | 'danger' | 'info' | 'violet' | 'sim'

const TONES: Record<string, Tone> = {
  // positive
  paid: 'ok', approved: 'ok', completed: 'ok', done: 'ok', received: 'ok', delivered: 'ok', active: 'ok', success: 'ok',
  connected: 'ok', verified: 'ok', won: 'ok', hired: 'ok', on_track: 'ok', reimbursed: 'ok', executed: 'ok',
  auto_approved: 'ok', present: 'ok', ok: 'ok', committed: 'ok', issued: 'ok', valid: 'ok', open: 'info',
  // in progress
  sent: 'info', submitted: 'info', in_progress: 'info', in_transit: 'info', scheduled: 'info', running: 'info',
  partially_paid: 'info', partially_received: 'info', interview: 'info', screening: 'info', applied: 'info',
  offer: 'info', proposal: 'info', negotiation: 'info', qualified: 'info', lead: 'neutral', remote: 'info',
  converted: 'info', staged: 'info', todo: 'neutral', planned: 'neutral', info: 'info', action: 'info',
  // attention
  pending: 'warn', pending_approval: 'warn', waiting_approval: 'warn', awaiting_approval: 'warn', at_risk: 'warn',
  needs_configuration: 'warn', warning: 'warn', medium: 'warn', on_leave: 'warn', sick: 'warn', outstanding: 'warn',
  awaiting_confirmation: 'warn', needs_input: 'warn', stale: 'warn', expired: 'warn', waiting: 'warn',
  // negative
  overdue: 'danger', rejected: 'danger', failed: 'danger', error: 'danger', denied: 'danger', delayed: 'danger',
  blocked: 'danger', lost: 'danger', high: 'danger', absent: 'danger', late: 'danger', critical: 'danger',
  // inert
  draft: 'neutral', void: 'neutral', cancelled: 'neutral', withdrawn: 'neutral', not_connected: 'neutral',
  inactive: 'neutral', closed: 'neutral', low: 'neutral', skipped: 'neutral', undone: 'neutral', terminated: 'neutral',
  // special
  simulated: 'sim',
}

export function statusTone(status: unknown): Tone {
  if (isNil(status)) return 'neutral'
  return TONES[String(status).toLowerCase()] ?? 'neutral'
}
