import { forwardRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { FlaskConical, Loader2, Lock } from 'lucide-react'
import { label as toLabel, statusTone, type Tone } from '../lib/format'

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

/* ---------- Buttons ---------- */

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'agent'

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-accent text-white hover:bg-accent-hover border border-transparent shadow-card',
  secondary: 'bg-panel text-fg border border-line-strong hover:bg-sunken',
  ghost: 'bg-transparent text-fg-2 border border-transparent hover:bg-sunken hover:text-fg',
  danger: 'bg-panel text-danger border border-danger/40 hover:bg-danger-soft',
  agent: 'bg-violet text-white hover:bg-violet-text border border-transparent shadow-card',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: 'sm' | 'md'
  icon?: ReactNode
  loading?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', size = 'md', icon, loading, className, children, disabled, type, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type ?? 'button'}
      disabled={disabled || loading}
      className={cx(
        'inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50',
        size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3 text-sm',
        VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  )
})

export const IconButton = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { label: string; tone?: 'light' | 'dark' }>(
  function IconButton({ label, tone = 'light', className, children, type, ...rest }, ref) {
    return (
      <button
        ref={ref}
        type={type ?? 'button'}
        aria-label={label}
        title={label}
        className={cx(
          'inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-colors disabled:opacity-40',
          tone === 'light' ? 'text-fg-2 hover:bg-sunken hover:text-fg' : 'text-nav-dim hover:bg-nav-2 hover:text-white',
          className,
        )}
        {...rest}
      >
        {children}
      </button>
    )
  },
)

/* ---------- Badges ---------- */

const TONE_CLASS: Record<Tone, string> = {
  neutral: 'bg-sunken text-fg-2 border-line',
  ok: 'bg-ok-soft text-ok border-ok/20',
  warn: 'bg-warn-soft text-warn border-warn/25',
  danger: 'bg-danger-soft text-danger border-danger/20',
  info: 'bg-accent-soft text-accent-text border-accent/20',
  violet: 'bg-violet-soft text-violet-text border-violet/20',
  sim: 'sim-hatch text-sim border-sim/40 border-dashed',
}

export function Badge({ tone = 'neutral', children, className, title }: { tone?: Tone; children: ReactNode; className?: string; title?: string }) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex max-w-full items-center gap-1 whitespace-nowrap rounded border px-1.5 py-px text-2xs font-medium leading-4',
        TONE_CLASS[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

/** A record or run status, coloured by meaning and always labelled in words. */
export function StatusBadge({ status, text }: { status: string | null | undefined; text?: string }) {
  if (!status) return <span className="text-fg-3">{'–'}</span>
  return (
    <Badge tone={statusTone(status)}>
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" aria-hidden />
      {text ?? toLabel(status)}
    </Badge>
  )
}

/** Marks anything that came from a demo simulator. Never styled like a real connection. */
export function SimulatedBadge({ className }: { className?: string }) {
  return (
    <Badge tone="sim" className={className} title="Demo fixture data from a simulator, not from the real system">
      <FlaskConical className="h-3 w-3" aria-hidden />
      Simulated
    </Badge>
  )
}

export function isSimulated(row: { source?: string | null; simulated?: boolean | null } | null | undefined): boolean {
  if (!row) return false
  return Boolean(row.simulated) || (typeof row.source === 'string' && row.source.startsWith('simulated:'))
}

export function SourceBadge({ row }: { row: { source?: string | null; simulated?: boolean | null } }) {
  if (isSimulated(row)) return <SimulatedBadge />
  if (typeof row.source === 'string' && row.source.startsWith('import:')) return <Badge tone="neutral">Imported</Badge>
  if (row.source === 'agent') return <Badge tone="violet">Agent</Badge>
  if (row.source === 'webhook') return <Badge tone="neutral">Webhook</Badge>
  if (row.source === 'workflow') return <Badge tone="neutral">Workflow</Badge>
  return null
}

/* ---------- Surfaces ---------- */

export function Card({ children, className, pad = true }: { children: ReactNode; className?: string; pad?: boolean }) {
  return <section className={cx('rounded-lg border border-line bg-panel shadow-card', pad && 'p-4', className)}>{children}</section>
}

export function CardHeader({ title, hint, actions, className }: { title: ReactNode; hint?: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <div className={cx('flex flex-wrap items-start justify-between gap-x-3 gap-y-1', className)}>
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-fg">{title}</h2>
        {hint ? <p className="mt-0.5 text-xs text-fg-3">{hint}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx('h-4 w-4 animate-spin text-fg-3', className)} aria-label="Loading" />
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton', className)} aria-hidden />
}

export function Avatar({ name, size = 28, className }: { name: string | null | undefined; size?: number; className?: string }) {
  const parts = (name ?? '?').trim().split(/\s+/)
  const text = ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : '')).toUpperCase()
  return (
    <span
      aria-hidden
      className={cx('inline-flex shrink-0 items-center justify-center rounded-full bg-accent-soft font-semibold text-accent-text', className)}
      style={{ width: size, height: size, fontSize: Math.max(10, Math.round(size * 0.38)) }}
    >
      {text}
    </span>
  )
}

/** Lettermark tile for an integration: initials on the connector's colour. No third-party logos. */
export function Lettermark({ initials, color, size = 36 }: { initials: string; color: string; size?: number }) {
  return (
    <span
      aria-hidden
      className="inline-flex shrink-0 items-center justify-center rounded-md font-semibold tracking-tight text-white"
      style={{ width: size, height: size, backgroundColor: color, fontSize: Math.round(size * 0.36) }}
    >
      {initials}
    </span>
  )
}

/* ---------- Form fields ---------- */

/** Controls fill their container unless the caller sets a width. */
function width(className?: string) {
  return /(^|\s)(w-|min-w-\[|flex-1)/.test(className ?? '') ? '' : 'w-full'
}

const CONTROL =
  'h-8 rounded-md border border-line-strong bg-panel px-2.5 text-sm text-fg placeholder:text-fg-3 transition-colors hover:border-fg-3/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20 disabled:bg-sunken disabled:text-fg-3'

export function Field({ label, hint, error, children, className, required }: { label: string; hint?: ReactNode; error?: string | null; children: ReactNode; className?: string; required?: boolean }) {
  return (
    <label className={cx('block min-w-0', className)}>
      <span className="mb-1 block text-xs font-medium text-fg-2">
        {label}
        {required ? <span className="text-danger"> *</span> : null}
      </span>
      {children}
      {error ? <span className="mt-1 block text-xs text-danger">{error}</span> : hint ? <span className="mt-1 block text-xs text-fg-3">{hint}</span> : null}
    </label>
  )
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={cx(CONTROL, width(className), className)} {...rest} />
})

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={cx(CONTROL, 'h-auto min-h-[72px] py-1.5', width(className), className)} {...rest} />
})

export interface Option {
  value: string
  label: string
}

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement> & { options: Option[]; placeholder?: string }>(function Select(
  { className, options, placeholder, ...rest },
  ref,
) {
  return (
    <select ref={ref} className={cx(CONTROL, 'appearance-none bg-[length:14px] bg-[right_8px_center] bg-no-repeat pr-7', width(className), className)} style={{ backgroundImage: CHEVRON }} {...rest}>
      {placeholder !== undefined ? <option value="">{placeholder}</option> : null}
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  )
})

const CHEVRON =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%2364718a' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")"

export function Checkbox({ checked, onChange, label, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: ReactNode; disabled?: boolean }) {
  return (
    <label className={cx('inline-flex items-center gap-2 text-sm', disabled ? 'text-fg-3' : 'cursor-pointer text-fg')}>
      <input type="checkbox" className="h-4 w-4 rounded border-line-strong accent-[rgb(var(--accent))]" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

/* ---------- Layout ---------- */

export function PageHeader({ title, description, actions, children }: { title: string; description?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  return (
    <header className="border-b border-line bg-panel">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 pb-3 pt-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight text-fg">{title}</h1>
          {description ? <p className="mt-0.5 max-w-[78ch] text-sm text-fg-2">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </header>
  )
}

export interface TabItem {
  to: string
  label: string
  end?: boolean
  locked?: string | null
  count?: number | null
  /** Force the highlight, for a detail route that belongs to this tab. */
  active?: boolean
}

/** Route tabs under a page header. A tab the role cannot use is shown locked, with the reason as a tooltip. */
export function RouteTabs({ tabs }: { tabs: TabItem[] }) {
  return (
    <nav className="scroll-thin -mb-px flex gap-1 overflow-x-auto px-3 sm:px-5" aria-label="Sections">
      {tabs.map((tab) =>
        tab.locked ? (
          <span key={tab.to} title={tab.locked} aria-disabled className="flex shrink-0 cursor-not-allowed items-center gap-1 border-b-2 border-transparent px-2.5 py-2 text-sm text-fg-3/70">
            <Lock className="h-3 w-3" aria-hidden />
            {tab.label}
          </span>
        ) : (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              cx(
                'flex shrink-0 items-center gap-1.5 border-b-2 px-2.5 py-2 text-sm transition-colors',
                isActive || tab.active ? 'border-accent font-medium text-accent-text' : 'border-transparent text-fg-2 hover:text-fg',
              )
            }
          >
            {tab.label}
            {tab.count ? <span className="nums rounded-full bg-sunken px-1.5 text-2xs font-medium text-fg-2">{tab.count}</span> : null}
          </NavLink>
        ),
      )}
    </nav>
  )
}

export function LocalTabs<T extends string>({ tabs, value, onChange, className }: { tabs: { value: T; label: string; count?: number | null }[]; value: T; onChange: (value: T) => void; className?: string }) {
  return (
    <div role="tablist" className={cx('scroll-thin flex gap-1 overflow-x-auto border-b border-line', className)}>
      {tabs.map((tab) => (
        <button
          key={tab.value}
          role="tab"
          type="button"
          aria-selected={tab.value === value}
          onClick={() => onChange(tab.value)}
          className={cx(
            '-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-2.5 py-2 text-sm transition-colors',
            tab.value === value ? 'border-accent font-medium text-accent-text' : 'border-transparent text-fg-2 hover:text-fg',
          )}
        >
          {tab.label}
          {tab.count !== undefined && tab.count !== null ? <span className="nums rounded-full bg-sunken px-1.5 text-2xs font-medium text-fg-2">{tab.count}</span> : null}
        </button>
      ))}
    </div>
  )
}

export function PageBody({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('space-y-4 p-4 sm:p-6', className)}>{children}</div>
}

/** Label/value pairs for record details. */
export function Facts({ items, columns = 2 }: { items: { label: string; value: ReactNode }[]; columns?: 1 | 2 | 3 }) {
  return (
    <dl className={cx('grid gap-x-6 gap-y-3', columns === 1 ? 'grid-cols-1' : columns === 2 ? 'grid-cols-1 xs:grid-cols-2' : 'grid-cols-1 xs:grid-cols-2 lg:grid-cols-3')}>
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="text-xs text-fg-3">{item.label}</dt>
          <dd className="mt-0.5 break-words text-sm text-fg">{item.value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** A compact figure with its label. Colour is never the only carrier of meaning: the delta has a sign and words. */
export function Stat({ label, value, detail, tone, to }: { label: string; value: ReactNode; detail?: ReactNode; tone?: Tone; to?: string | null }) {
  const body = (
    <>
      <div className="text-xs text-fg-3">{label}</div>
      <div className="nums mt-1 text-xl font-semibold tracking-tight text-fg">{value}</div>
      {detail ? (
        <div className={cx('mt-0.5 text-xs', tone === 'danger' ? 'text-danger' : tone === 'ok' ? 'text-ok' : tone === 'warn' ? 'text-warn' : 'text-fg-3')}>{detail}</div>
      ) : null}
    </>
  )
  const base = 'block min-w-0 rounded-lg border border-line bg-panel p-3.5 shadow-card'
  return to ? (
    <Link to={to} className={cx(base, 'transition-colors hover:border-accent/50')}>
      {body}
    </Link>
  ) : (
    <div className={base}>{body}</div>
  )
}

export function Note({ tone = 'info', children, className, icon, ...rest }: { tone?: 'info' | 'warn' | 'sim' | 'danger' | 'ok' | 'violet'; children: ReactNode; className?: string; icon?: ReactNode; 'data-testid'?: string }) {
  const tones = {
    info: 'border-accent/20 bg-accent-soft text-fg',
    warn: 'border-warn/25 bg-warn-soft text-fg',
    danger: 'border-danger/25 bg-danger-soft text-fg',
    ok: 'border-ok/25 bg-ok-soft text-fg',
    violet: 'border-violet/20 bg-violet-soft text-fg',
    sim: 'sim-hatch border-dashed border-sim/40 text-fg',
  }
  return (
    <div className={cx('flex items-start gap-2 rounded-md border px-3 py-2 text-sm', tones[tone], className)} {...rest}>
      {icon ? <span className="mt-0.5 shrink-0">{icon}</span> : null}
      <div className="min-w-0">{children}</div>
    </div>
  )
}

export function Meter({ value, tone = 'info' }: { value: number | null | undefined; tone?: 'info' | 'warn' | 'danger' | 'ok' }) {
  const pct = Math.max(0, Math.min(100, Number(value ?? 0)))
  const fill = { info: 'bg-accent', warn: 'bg-warn', danger: 'bg-danger', ok: 'bg-ok' }[tone]
  const track = { info: 'bg-accent-soft', warn: 'bg-warn-soft', danger: 'bg-danger-soft', ok: 'bg-ok-soft' }[tone]
  return (
    <div className={cx('h-1.5 w-full overflow-hidden rounded-full', track)} role="presentation">
      <div className={cx('h-full rounded-full', fill)} style={{ width: `${pct}%` }} />
    </div>
  )
}
