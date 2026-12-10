import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Ban, Check, ChevronDown, ChevronRight, Clock, Cpu, Loader2, Minus, ShieldAlert, X } from 'lucide-react'
import type { AgentStage, ToolCall } from '../api/types'
import { byFormat, duration, label as toLabel } from '../lib/format'
import { Badge, StatusBadge, cx } from '../components/ui'
import { RiskBadge } from './blocks'
import { describeStatus, stageSlots, type PlanStep, type StageSlot } from './runState'

/** The chip that says who answered: exactly what the backend reported. */
export function EngineChip({ engine, label, model, compact }: { engine?: string | null; label?: string | null; model?: string | null; compact?: boolean }) {
  const usesModel = Boolean(engine) && engine !== 'deterministic'
  const isModel = usesModel && Boolean(model)
  // Exactly what the backend reports: the model name, or the deterministic engine.
  const text = isModel ? String(model) : usesModel ? (label ?? 'Language model') : 'Deterministic engine'
  return (
    <span
      title={label ?? (isModel ? `Planned and phrased by ${model}; tools ran in code` : 'Deterministic engine: no language model connected')}
      className={cx(
        'inline-flex items-center gap-1 whitespace-nowrap rounded-full border font-medium',
        compact ? 'px-1.5 py-px text-2xs' : 'px-2 py-0.5 text-xs',
        usesModel ? 'border-violet/30 bg-violet-soft text-violet-text' : 'border-line-strong bg-panel text-fg-2',
      )}
      data-testid="engine-chip"
    >
      <Cpu className="h-3 w-3" aria-hidden />
      {text}
    </span>
  )
}

function StageIcon({ slot }: { slot: StageSlot }) {
  switch (slot.status) {
    case 'ok':
      return <Check className="h-3 w-3" aria-hidden />
    case 'running':
      return <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
    case 'failed':
      return <X className="h-3 w-3" aria-hidden />
    case 'blocked':
      return <ShieldAlert className="h-3 w-3" aria-hidden />
    case 'waiting':
      return <Clock className="h-3 w-3" aria-hidden />
    case 'skipped':
      return <Minus className="h-3 w-3" aria-hidden />
    default:
      return <span className="nums text-[10px] font-semibold leading-none">{slot.index}</span>
  }
}

const NODE: Record<string, string> = {
  ok: 'border-violet bg-violet text-white',
  running: 'border-violet bg-panel text-violet ring-4 ring-violet/15',
  failed: 'border-danger bg-danger text-white',
  blocked: 'border-danger bg-danger text-white',
  waiting: 'border-warn bg-warn-soft text-warn',
  skipped: 'border-dashed border-line-strong bg-panel text-fg-3',
  pending: 'border-line-strong bg-panel text-fg-3',
}

const STATUS_WORD: Record<string, string> = {
  ok: 'done',
  running: 'running',
  failed: 'failed',
  blocked: 'blocked',
  waiting: 'waiting',
  skipped: 'skipped',
  pending: 'not started',
}

/** The nine stages as a rail. Each node fills in as its event arrives. */
export function StageTimeline({ stages, labels = true }: { stages: AgentStage[] | null | undefined; labels?: boolean }) {
  const slots = stageSlots(stages)
  return (
    <ol className="flex w-full items-start" aria-label="Orchestration stages" data-testid="stage-timeline">
      {slots.map((slot, i) => {
        const reached = slot.status !== 'pending'
        return (
          <li key={slot.key} className="relative flex min-w-0 flex-1 flex-col items-center" data-stage={slot.key} data-status={slot.status} title={`${slot.index}. ${slot.name}: ${STATUS_WORD[slot.status]}${slot.detail ? `. ${slot.detail}` : ''}`}>
            {i > 0 ? (
              <span
                aria-hidden
                className={cx('absolute right-1/2 top-[10px] h-0.5 w-full -translate-y-1/2 transition-colors duration-200', reached ? (slot.status === 'skipped' ? 'bg-line-strong' : 'bg-violet/60') : 'bg-line')}
              />
            ) : null}
            <span className={cx('relative z-[1] flex h-5 w-5 items-center justify-center rounded-full border transition-all duration-200', NODE[slot.status] ?? NODE.pending)}>
              <StageIcon slot={slot} />
            </span>
            {labels ? (
              <span className={cx('mt-1 hidden w-full px-0.5 text-center text-[10.5px] leading-tight lg:block', slot.status === 'pending' || slot.status === 'skipped' ? 'text-fg-3' : 'text-fg-2', slot.status === 'running' && 'font-medium text-violet-text')}>
                {slot.name.replace('Natural-language response', 'Response').replace('Result verification', 'Verification').replace('Permission validation', 'Permissions').replace('Intent recognition', 'Intent').replace('Context retrieval', 'Context').replace('Action planning', 'Plan').replace('Tool selection', 'Tools').replace('Audit logging', 'Audit')}
              </span>
            ) : null}
            <span className="sr-only">
              {slot.name}: {STATUS_WORD[slot.status]}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export function StageList({ stages }: { stages: AgentStage[] | null | undefined }) {
  const slots = stageSlots(stages)
  return (
    <ol className="space-y-1.5">
      {slots.map((slot) => (
        <li key={slot.key} className="flex items-start gap-2 text-sm">
          <span className={cx('mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border', NODE[slot.status] ?? NODE.pending)}>
            <StageIcon slot={slot} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className={cx('font-medium', slot.status === 'pending' || slot.status === 'skipped' ? 'text-fg-3' : 'text-fg')}>{slot.name}</span>
              <span className="text-xs text-fg-3">
                {STATUS_WORD[slot.status]}
                {slot.status !== 'pending' && slot.status !== 'skipped' && slot.status !== 'running' ? `, ${duration(slot.duration_ms)}` : ''}
              </span>
            </div>
            {slot.detail ? <div className="break-words text-xs text-fg-2">{slot.detail}</div> : null}
          </div>
        </li>
      ))}
    </ol>
  )
}

export function PlanView({ steps, activeCount }: { steps: PlanStep[]; activeCount?: number }) {
  if (steps.length === 0) return <div className="text-sm text-fg-3">No plan was made for this request.</div>
  return (
    <ol className="space-y-1" data-testid="agent-plan">
      {steps.map((step, i) => (
        <li key={step.n} className="flex items-start gap-2 text-sm">
          <span className={cx('nums mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded text-[10px] font-semibold', activeCount !== undefined && i < activeCount ? 'bg-violet text-white' : 'bg-sunken text-fg-2')}>{step.n}</span>
          <span className="text-fg">{step.text}</span>
        </li>
      ))}
    </ol>
  )
}

function argText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export function ToolLog({ tools, onNavigate }: { tools: ToolCall[]; onNavigate?: () => void }) {
  if (tools.length === 0) return <div className="text-sm text-fg-3">No tool was called.</div>
  return (
    <ul className="space-y-2" data-testid="tool-log">
      {tools.map((tool, i) => {
        const args = Object.entries(tool.args ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== '')
        const checks = (tool.checks ?? []) as { check?: string; expected?: unknown; actual?: unknown; ok?: boolean }[]
        return (
          <li key={`${tool.name}-${i}`} className="rounded-md border border-line bg-panel px-2.5 py-2">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-sm font-medium text-fg">{tool.title}</span>
              <code className="rounded bg-sunken px-1 py-px font-mono text-[11px] text-fg-2">{tool.name}</code>
              <RiskBadge risk={tool.risk} />
              <StatusBadge status={tool.status} />
              {tool.duration_ms ? <span className="nums text-xs text-fg-3">{duration(tool.duration_ms)}</span> : null}
              {tool.link ? (
                <Link to={tool.link} onClick={onNavigate} className="ml-auto text-xs font-medium text-accent-text hover:underline">
                  Open module
                </Link>
              ) : null}
            </div>
            {args.length > 0 ? (
              <dl className="mt-1.5 flex flex-wrap gap-1">
                {args.map(([key, value]) => (
                  <div key={key} className="inline-flex max-w-full items-baseline gap-1 rounded border border-line bg-bg px-1.5 py-px font-mono text-[11px]">
                    <dt className="text-fg-3">{key}</dt>
                    <dd className="truncate text-fg">{argText(value)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <div className="mt-1 text-xs text-fg-3">No arguments.</div>
            )}
            {tool.summary ? <div className="mt-1.5 text-xs text-fg-2">{tool.summary}</div> : null}
            {checks.length > 0 ? (
              <ul className="mt-1.5 space-y-0.5 border-t border-line pt-1.5">
                {checks.map((check, j) => (
                  <li key={j} className="flex items-start gap-1.5 text-xs text-fg-2">
                    {check.ok ? <Check className="mt-0.5 h-3 w-3 shrink-0 text-ok" aria-label="Passed" /> : <X className="mt-0.5 h-3 w-3 shrink-0 text-danger" aria-label="Failed" />}
                    <span className="min-w-0">
                      {toLabel(check.check)}
                      {check.expected !== undefined ? (
                        <span className="nums text-fg-3">
                          {' '}
                          (expected {byFormat(check.expected)}, found {byFormat(check.actual)})
                        </span>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
}

export interface TraceData {
  status: string | null
  outcome?: string | null
  engine?: string | null
  engineLabel?: string | null
  model?: string | null
  intent?: string | null
  confidence?: number | null
  stages: AgentStage[]
  plan: PlanStep[]
  tools: ToolCall[]
  dataAccessed?: Record<string, number> | null
  live?: boolean
}

/** Timeline, status, plan and tool log of one run. */
export function RunTrace({ trace, defaultOpen, onNavigate, wide }: { trace: TraceData; defaultOpen?: boolean; onNavigate?: () => void; wide?: boolean }) {
  const [open, setOpen] = useState(Boolean(defaultOpen))
  const info = describeStatus(trace.live ? null : trace.status, trace.outcome)
  const accessed = Object.entries(trace.dataAccessed ?? {})
  const executed = trace.tools.filter((t) => t.status === 'executed').length
  return (
    <div className="rounded-lg border border-line bg-bg/70" data-testid="run-trace" data-run-status={trace.live ? 'streaming' : (trace.status ?? '')}>
      <div className="px-3 pb-2 pt-3">
        <StageTimeline stages={trace.stages} labels={wide} />
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line px-3 py-1.5">
        <Badge tone={info.tone === 'violet' ? 'violet' : info.tone}>
          {trace.live ? <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> : info.tone === 'danger' ? <Ban className="h-3 w-3" aria-hidden /> : null}
          {info.label}
        </Badge>
        <span className="min-w-0 flex-1 text-xs text-fg-2">{info.explanation}</span>
        <button type="button" className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium text-fg-2 hover:bg-sunken hover:text-fg" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
          Plan and tool log
          <span className="nums font-normal text-fg-3">
            {trace.plan.length} {trace.plan.length === 1 ? 'step' : 'steps'}, {trace.tools.length} {trace.tools.length === 1 ? 'tool' : 'tools'}
          </span>
        </button>
      </div>
      {open ? (
        <div className={cx('grid gap-4 border-t border-line px-3 py-3', wide ? 'lg:grid-cols-2' : '')}>
          <div className="min-w-0 space-y-3">
            <div>
              <h5 className="mb-1.5 text-xs font-medium text-fg-3">Plan{trace.status === 'awaiting_confirmation' ? ' (shown before anything is executed)' : ''}</h5>
              <PlanView steps={trace.plan} activeCount={trace.live ? undefined : executed > 0 ? trace.plan.length : 0} />
            </div>
            <div>
              <h5 className="mb-1.5 text-xs font-medium text-fg-3">Stages</h5>
              <StageList stages={trace.stages} />
            </div>
          </div>
          <div className="min-w-0 space-y-3">
            <div>
              <h5 className="mb-1.5 text-xs font-medium text-fg-3">Tool execution log</h5>
              <ToolLog tools={trace.tools} onNavigate={onNavigate} />
            </div>
            {trace.intent || accessed.length > 0 ? (
              <div className="space-y-1 text-xs text-fg-2">
                {trace.intent ? (
                  <div>
                    Recognised intent: <code className="rounded bg-sunken px-1 py-px font-mono text-[11px]">{trace.intent}</code>
                    {typeof trace.confidence === 'number' ? <span className="nums text-fg-3"> ({Math.round(trace.confidence * 100)}% confidence)</span> : null}
                  </div>
                ) : null}
                {accessed.length > 0 ? (
                  <div>
                    Data accessed:{' '}
                    {accessed.map(([key, count]) => (
                      <span key={key} className="nums mr-1.5 inline-block rounded border border-line bg-panel px-1.5 py-px">
                        {count} {toLabel(key).toLowerCase()}
                      </span>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  )
}
