import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowDown, ArrowUp, ArrowUpRight, Ban, Check, CheckCircle2, ChevronsUpDown, Clock, Download, FileText, FlaskConical, Info, ShieldAlert, ShieldCheck, Trophy, X, XCircle } from 'lucide-react'
import { downloadUrl } from '../api/client'
import type {
  ActionPreviewBlock,
  ApprovalStatusBlock,
  ChartBlock,
  ComparisonBlock,
  KpisBlock,
  NoticeBlock,
  QuestionBlock,
  RecordBlock,
  ReportBlock,
  ResultBlock,
  Row,
  TableBlock,
} from '../api/types'
import { byFormat, dateTime, label as toLabel, money } from '../lib/format'
import { navLabel } from '../lib/nav'
import { Badge, Button, SimulatedBadge, StatusBadge, cx } from '../components/ui'
import { ChartWithTable } from '../components/charts'

/** Everything a block needs from the run it belongs to. */
export interface BlockContext {
  runId?: string | null
  /** Index of this block in `run.blocks` (for the server-side table export); undefined for nested tables. */
  blockIndex?: number
  /** Current run status: decides whether a confirmation card is still live. */
  runStatus?: string | null
  confirmationExpired?: boolean
  /** Live approval status from the run, which replaces the snapshot stored in the message. */
  liveApproval?: ApprovalStatusBlock | null
  busy?: string | null
  onConfirm?: (runId: string, token: string) => void
  onCancel?: (runId: string) => void
  onAnswer?: (text: string, answer: { run_id: string; field: string; value: unknown; label: string }) => void
  /** Called before following a link out of the agent (the dock closes itself on small screens). */
  onNavigate?: () => void
  /** True while this is the newest turn: only then may a question be answered or a preview confirmed. */
  interactive?: boolean
}

function moduleOfLink(link: string): string {
  const first = link.split('?')[0].split('/')[1] ?? ''
  return navLabel(first === '' ? 'dashboard' : first === 'audit' ? 'audit' : first)
}

function BlockShell({ title, children, actions, tone }: { title?: ReactNode; children: ReactNode; actions?: ReactNode; tone?: 'plain' | 'violet' }) {
  return (
    <section className={cx('overflow-hidden rounded-lg border bg-panel', tone === 'violet' ? 'border-violet/30' : 'border-line')}>
      {title || actions ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
          <h4 className="min-w-0 text-sm font-semibold text-fg">{title}</h4>
          {actions ? <div className="flex items-center gap-1.5">{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  )
}

function ModuleLink({ link, onNavigate }: { link: string; onNavigate?: () => void }) {
  return (
    <Link to={link} onClick={onNavigate} className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-accent-text hover:bg-accent-soft">
      Open in {moduleOfLink(link)}
      <ArrowUpRight className="h-3 w-3" aria-hidden />
    </Link>
  )
}

/* ---------- kpis ---------- */

export function KpisBlockView({ block }: { block: KpisBlock }) {
  return (
    <section aria-label={block.title ?? 'Key figures'}>
      {block.title ? <h4 className="mb-1.5 text-xs font-medium text-fg-3">{block.title}</h4> : null}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {block.items.map((item, i) => (
          <div key={`${item.label}-${i}`} className="min-w-0 rounded-lg border border-line bg-panel px-3 py-2.5">
            <div className="truncate text-xs text-fg-3">{item.label}</div>
            <div className={cx('nums mt-0.5 break-words text-lg font-semibold tracking-tight', item.tone === 'danger' || item.tone === 'error' ? 'text-danger' : item.tone === 'warning' ? 'text-warn' : 'text-fg')}>
              {byFormat(item.value, item.format)}
            </div>
            {item.detail ? <div className="mt-0.5 text-xs text-fg-3">{item.detail}</div> : null}
          </div>
        ))}
      </div>
    </section>
  )
}

/* ---------- table ---------- */

function toCsv(block: TableBlock): string {
  const esc = (value: unknown) => {
    const text = value === null || value === undefined ? '' : String(value)
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  const lines = [block.columns.map((c) => esc(c.label)).join(',')]
  for (const row of block.rows) lines.push(block.columns.map((c) => esc(row[c.key])).join(','))
  return lines.join('\n')
}

function isRight(type?: string) {
  return type === 'number' || type === 'currency' || type === 'percent' || type === 'days'
}

export function TableBlockView({ block, context, embedded }: { block: TableBlock; context?: BlockContext; embedded?: boolean }) {
  const [sort, setSort] = useState<{ key: string; order: 'asc' | 'desc' } | null>(null)
  const rows = useMemo(() => {
    if (!sort) return block.rows
    const copy = [...block.rows]
    copy.sort((a: Row, b: Row) => {
      const x = a[sort.key]
      const y = b[sort.key]
      if (x === y) return 0
      if (x === null || x === undefined) return 1
      if (y === null || y === undefined) return -1
      const r = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en-GB', { numeric: true })
      return sort.order === 'asc' ? r : -r
    })
    return copy
  }, [block.rows, sort])

  const serverExport = context?.runId && context.blockIndex !== undefined ? `/api/agent/runs/${context.runId}/blocks/${context.blockIndex}/export` : null
  const clientCsv = () => {
    const blob = new Blob([toCsv(block)], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${(block.title ?? 'table').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const table = (
    <>
      <div className="scroll-thin max-h-[420px] overflow-auto">
        <table className="w-full border-collapse text-sm">
          <thead className="sticky top-0 z-[1]">
            <tr className="border-b border-line bg-bg text-left">
              {block.columns.map((column) => {
                const active = sort?.key === column.key
                return (
                  <th key={column.key} scope="col" aria-sort={active ? (sort?.order === 'asc' ? 'ascending' : 'descending') : undefined} className={cx('whitespace-nowrap px-3 py-1.5 text-xs font-medium text-fg-3', isRight(column.type) && 'text-right')}>
                    <button
                      type="button"
                      className={cx('inline-flex items-center gap-1 rounded hover:text-fg', active && 'text-fg', isRight(column.type) && 'flex-row-reverse')}
                      onClick={() => setSort({ key: column.key, order: active && sort?.order === 'asc' ? 'desc' : 'asc' })}
                    >
                      {column.label}
                      {active ? sort?.order === 'asc' ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" /> : <ChevronsUpDown className="h-3 w-3 opacity-40" />}
                    </button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-b border-line/70 last:border-b-0">
                {block.columns.map((column) => (
                  <td key={column.key} className={cx('px-3 py-1.5 text-fg', isRight(column.type) && 'nums text-right', (column.type !== 'text' && column.type !== undefined) || String(row[column.key] ?? '').length <= 18 ? 'whitespace-nowrap' : 'min-w-[11rem]')}>
                    {column.type === 'status' ? <StatusBadge status={row[column.key] as string} /> : byFormat(row[column.key], column.type)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          {block.totals && Object.keys(block.totals).length > 0 ? (
            <tfoot>
              <tr className="border-t border-line-strong bg-bg font-medium">
                {block.columns.map((column, i) => (
                  <td key={column.key} className={cx('px-3 py-1.5', isRight(column.type) && 'nums whitespace-nowrap text-right')}>
                    {block.totals && block.totals[column.key] !== undefined ? byFormat(block.totals[column.key], column.type) : i === 0 ? 'Total' : ''}
                  </td>
                ))}
              </tr>
            </tfoot>
          ) : null}
        </table>
        {rows.length === 0 ? <div className="px-3 py-5 text-center text-sm text-fg-3">No rows.</div> : null}
      </div>
      {block.truncated || block.note ? (
        <div className="space-y-0.5 border-t border-line bg-bg/60 px-3 py-1.5 text-xs text-fg-3">
          {block.truncated ? (
            <div>
              Showing {block.row_count ?? rows.length} of {block.total_rows} rows.{block.link ? ' Open the module for all of them.' : ''}
            </div>
          ) : null}
          {block.note ? <div>{block.note}</div> : null}
        </div>
      ) : null}
    </>
  )

  if (embedded) return <div className="overflow-hidden rounded-md border border-line">{table}</div>

  return (
    <BlockShell
      title={
        <>
          {block.title ?? 'Results'}
          <span className="nums ml-2 text-xs font-normal text-fg-3">
            {block.total_rows ?? rows.length} {(block.total_rows ?? rows.length) === 1 ? 'row' : 'rows'}
          </span>
        </>
      }
      actions={
        <>
          {block.link ? <ModuleLink link={block.link} onNavigate={context?.onNavigate} /> : null}
          {serverExport ? (
            <a href={downloadUrl(serverExport, { format: 'csv' })} download className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-fg-2 hover:bg-sunken hover:text-fg">
              <Download className="h-3 w-3" aria-hidden />
              CSV
            </a>
          ) : (
            <button type="button" onClick={clientCsv} className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-fg-2 hover:bg-sunken hover:text-fg">
              <Download className="h-3 w-3" aria-hidden />
              CSV
            </button>
          )}
        </>
      }
    >
      {table}
    </BlockShell>
  )
}

/* ---------- chart ---------- */

export function ChartBlockView({ block }: { block: ChartBlock }) {
  return (
    <BlockShell title={block.title ?? 'Chart'}>
      <div className="p-3">
        <ChartWithTable kind={block.kind} data={block.data} xKey={block.x_key} series={block.series} height={220} />
      </div>
    </BlockShell>
  )
}

/* ---------- comparison ---------- */

export function ComparisonBlockView({ block, context }: { block: ComparisonBlock; context?: BlockContext }) {
  const items = [...block.items].sort((a, b) => a.rank - b.rank)
  const recommended = items.find((i) => i.recommended)
  return (
    <BlockShell title={block.title ?? 'Comparison'} actions={block.link ? <ModuleLink link={block.link} onNavigate={context?.onNavigate} /> : null}>
      {block.recommendation ? (
        <div className="flex items-start gap-2.5 border-b border-line bg-ok-soft/60 px-3 py-2.5">
          <Trophy className="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden />
          <div className="min-w-0 text-sm">
            <div className="font-semibold text-fg">
              Recommended: {block.recommendation.name}
              {block.recommendation.number ? <span className="ml-1.5 font-normal text-fg-3">{block.recommendation.number}</span> : null}
              {block.recommendation.total_score !== undefined ? <span className="nums ml-2 font-normal text-fg-2">score {block.recommendation.total_score} of 100</span> : null}
            </div>
            {block.recommendation.reasons && block.recommendation.reasons.length > 0 ? (
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-fg-2">
                {block.recommendation.reasons.map((reason, i) => (
                  <li key={i}>{reason}</li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
      ) : null}
      <div className="scroll-thin overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-line bg-bg text-left text-xs text-fg-3">
              <th scope="col" className="px-3 py-1.5 font-medium">
                Criterion
              </th>
              <th scope="col" className="px-3 py-1.5 text-right font-medium">
                Weight
              </th>
              {items.map((item) => (
                <th key={item.id} scope="col" className={cx('min-w-[130px] px-3 py-1.5 text-right font-medium', item.recommended && 'bg-ok-soft/60 text-fg')}>
                  <div className="text-fg">{item.name}</div>
                  <div className="font-normal">{item.number}</div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.criteria.map((criterion) => {
              const best = Math.max(...items.map((i) => i.scores[criterion.key] ?? 0))
              return (
                <tr key={criterion.key} className="border-b border-line/70">
                  <th scope="row" className="px-3 py-1.5 text-left font-normal text-fg">
                    {criterion.label}
                    <span className="ml-1.5 text-xs text-fg-3">{criterion.direction === 'lower' ? 'lower is better' : criterion.direction === 'higher' ? 'higher is better' : ''}</span>
                  </th>
                  <td className="nums px-3 py-1.5 text-right text-fg-2">{block.weights[criterion.key] ?? criterion.weight ?? 0}%</td>
                  {items.map((item) => {
                    const score = item.scores[criterion.key]
                    return (
                      <td key={item.id} className={cx('nums px-3 py-1.5 text-right', item.recommended && 'bg-ok-soft/40')}>
                        <div className={cx('text-fg', score === best && best > 0 && 'font-semibold')}>{byFormat(item.values[criterion.key], criterion.format ?? criterion.unit)}</div>
                        <div className="text-xs text-fg-3">score {score ?? 0}</div>
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
          <tfoot>
            <tr className="border-t border-line-strong bg-bg font-semibold">
              <td className="px-3 py-2">Weighted score</td>
              <td className="nums px-3 py-2 text-right font-normal text-fg-3">100%</td>
              {items.map((item) => (
                <td key={item.id} className={cx('nums px-3 py-2 text-right', item.recommended && 'bg-ok-soft/60')}>
                  {item.total_score}
                  <span className="ml-1.5 text-xs font-normal text-fg-3">rank {item.rank}</span>
                </td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="border-t border-line bg-bg/60 px-3 py-1.5 text-xs text-fg-3">
        Scores run from 0 to 100 per criterion and are weighted as shown.{block.price_basis ? ` Price basis: ${block.price_basis}.` : ''}
        {block.note ? ` ${block.note}` : ''}
        {recommended ? null : ' No recommendation was made.'}
      </div>
    </BlockShell>
  )
}

/* ---------- record ---------- */

export function RecordBlockView({ block, context }: { block: RecordBlock; context?: BlockContext }) {
  // A stored message keeps the status the record had then. Once the approval it waited for is decided,
  // say that the badge is a snapshot instead of showing it next to the live approval as if it were current.
  const stale = block.status === 'pending_approval' && Boolean(context?.liveApproval) && context?.liveApproval?.status !== 'pending'
  return (
    <BlockShell
      title={
        <span className="flex flex-wrap items-center gap-2">
          <FileText className="h-3.5 w-3.5 text-fg-3" aria-hidden />
          {block.title}
          {block.status ? stale ? <Badge tone="neutral">{toLabel(block.status)} when this was written</Badge> : <StatusBadge status={block.status} /> : null}
          {block.simulated ? <SimulatedBadge /> : null}
        </span>
      }
      actions={block.link ? <ModuleLink link={block.link} onNavigate={context?.onNavigate} /> : null}
    >
      <dl className="grid grid-cols-1 gap-x-6 gap-y-2 px-3 py-2.5 xs:grid-cols-2">
        {block.fields.map((field, i) => (
          <div key={`${field.label}-${i}`} className="min-w-0">
            <dt className="text-xs text-fg-3">{field.label}</dt>
            <dd className="break-words text-sm text-fg">{byFormat(field.value, field.format)}</dd>
          </div>
        ))}
      </dl>
    </BlockShell>
  )
}

/* ---------- report ---------- */

export function ReportBlockView({ block }: { block: ReportBlock }) {
  const [open, setOpen] = useState(true)
  return (
    <BlockShell
      title={
        <span className="flex items-center gap-2">
          <FileText className="h-3.5 w-3.5 text-fg-3" aria-hidden />
          {block.title}
        </span>
      }
      actions={
        <>
          {(block.downloads ?? []).map((d) => (
            <a key={d.format} href={d.url} download className="inline-flex items-center gap-1 rounded border border-line-strong px-2 py-1 text-xs font-medium text-fg hover:bg-sunken">
              <Download className="h-3 w-3" aria-hidden />
              {d.label}
            </a>
          ))}
          <button type="button" onClick={() => setOpen((v) => !v)} className="rounded px-1.5 py-1 text-xs font-medium text-fg-2 hover:bg-sunken" aria-expanded={open}>
            {open ? 'Collapse' : 'Expand'}
          </button>
        </>
      }
    >
      {open ? (
        <div className="space-y-4 px-3 py-3">
          {(block.sections ?? []).map((section, i) => (
            <div key={i}>
              <h5 className="text-sm font-semibold text-fg">{section.heading}</h5>
              {section.text ? <p className="mt-0.5 max-w-[80ch] text-sm text-fg-2">{section.text}</p> : null}
              {section.table ? (
                <div className="mt-2">
                  <TableBlockView block={section.table} embedded />
                </div>
              ) : null}
            </div>
          ))}
          {(!block.sections || block.sections.length === 0) && block.markdown ? <pre className="scroll-thin overflow-x-auto whitespace-pre-wrap font-sans text-sm text-fg-2">{block.markdown}</pre> : null}
        </div>
      ) : null}
    </BlockShell>
  )
}

/* ---------- notice ---------- */

const NOTICE: Record<NoticeBlock['tone'], { box: string; icon: ReactNode }> = {
  info: { box: 'border-accent/25 bg-accent-soft', icon: <Info className="h-4 w-4 text-accent" aria-hidden /> },
  success: { box: 'border-ok/25 bg-ok-soft', icon: <CheckCircle2 className="h-4 w-4 text-ok" aria-hidden /> },
  warning: { box: 'border-warn/30 bg-warn-soft', icon: <AlertTriangle className="h-4 w-4 text-warn" aria-hidden /> },
  error: { box: 'border-danger/30 bg-danger-soft', icon: <XCircle className="h-4 w-4 text-danger" aria-hidden /> },
  denied: { box: 'border-danger/30 bg-danger-soft', icon: <ShieldAlert className="h-4 w-4 text-danger" aria-hidden /> },
  simulated: { box: 'sim-hatch border-dashed border-sim/50', icon: <FlaskConical className="h-4 w-4 text-sim" aria-hidden /> },
}

export function NoticeBlockView({ block, context }: { block: NoticeBlock; context?: BlockContext }) {
  const style = NOTICE[block.tone] ?? NOTICE.info
  return (
    <div className={cx('flex items-start gap-2.5 rounded-lg border px-3 py-2.5', style.box)} role={block.tone === 'error' || block.tone === 'denied' ? 'alert' : 'note'} data-tone={block.tone}>
      <span className="mt-0.5 shrink-0">{style.icon}</span>
      <div className="min-w-0 text-sm">
        <div className="flex flex-wrap items-center gap-2 font-semibold text-fg">
          {block.title}
          {block.tone === 'simulated' ? <SimulatedBadge /> : null}
        </div>
        {block.text ? <p className="mt-0.5 max-w-[80ch] text-fg-2">{block.text}</p> : null}
        {block.link ? (
          <div className="-ml-1.5 mt-1">
            <ModuleLink link={block.link} onNavigate={context?.onNavigate} />
          </div>
        ) : null}
      </div>
    </div>
  )
}

/* ---------- approval chain (shared with the Approval Center) ---------- */

export interface ChainStep {
  position?: number
  role?: string | null
  role_name?: string | null
  approver_role?: string | null
  approvers?: string[]
  status?: string | null
  escalated_from?: string | null
  decided_by?: string | null
  decided_by_name?: string | null
  decided_at?: string | null
  comment?: string | null
}

export function ApprovalChain({ steps, autoApproved }: { steps: ChainStep[]; autoApproved?: boolean }) {
  if (steps.length === 0) {
    return <div className="text-sm text-fg-2">{autoApproved ? 'No approver was needed: the policy approved this automatically.' : 'No approval steps.'}</div>
  }
  return (
    <ol className="space-y-0">
      {steps.map((step, i) => {
        const status = step.status ?? 'pending'
        const done = status === 'approved'
        const rejected = status === 'rejected'
        const role = step.role_name ?? step.role ?? toLabel(step.approver_role)
        return (
          <li key={i} className="relative flex gap-3 pb-3 last:pb-0">
            {i < steps.length - 1 ? <span className="absolute left-[11px] top-6 h-[calc(100%-20px)] w-px bg-line-strong" aria-hidden /> : null}
            <span
              className={cx(
                'relative z-[1] flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-2xs font-semibold',
                done ? 'border-ok bg-ok text-white' : rejected ? 'border-danger bg-danger text-white' : status === 'pending' ? 'border-warn bg-warn-soft text-warn' : 'border-line-strong bg-panel text-fg-3',
              )}
            >
              {done ? <Check className="h-3.5 w-3.5" /> : rejected ? <X className="h-3.5 w-3.5" /> : (step.position ?? i + 1)}
            </span>
            <div className="min-w-0 flex-1 text-sm">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="font-medium text-fg">{role}</span>
                <StatusBadge status={status} text={status === 'pending' ? 'Waiting' : undefined} />
              </div>
              <div className="text-xs text-fg-2">
                {step.decided_by_name || step.decided_by ? (
                  <>
                    {done ? 'Approved' : rejected ? 'Rejected' : 'Decided'} by {step.decided_by_name ?? step.decided_by}
                    {step.decided_at ? ` on ${dateTime(step.decided_at)}` : ''}
                  </>
                ) : step.approvers && step.approvers.length > 0 ? (
                  <>Can decide: {step.approvers.join(', ')}</>
                ) : (
                  'Nobody currently holds this role'
                )}
                {step.escalated_from ? <span className="text-fg-3"> (escalated from {toLabel(step.escalated_from)}: nobody approves their own request)</span> : null}
              </div>
              {step.comment ? <div className="mt-1 rounded border border-line bg-bg px-2 py-1 text-xs text-fg-2">&ldquo;{step.comment}&rdquo;</div> : null}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/* ---------- action_preview: the confirmation card ---------- */

export function ConfirmationCard({ block, context }: { block: ActionPreviewBlock; context?: BlockContext }) {
  const runId = block.confirmation?.run_id ?? context?.runId ?? null
  const token = block.confirmation?.token
  const status = context?.runStatus
  const waiting = status === 'awaiting_confirmation' || status === null || status === undefined
  const expired = Boolean(context?.confirmationExpired) || (block.confirmation?.expires_at ? new Date(block.confirmation.expires_at).getTime() < Date.now() : false)
  const live = waiting && !expired && Boolean(runId && token) && context?.interactive !== false
  const blocked = Boolean(block.approval?.blocked)
  const confirming = context?.busy === `confirm:${runId}`
  const cancelling = context?.busy === `cancel:${runId}`

  let resolved: { text: string; tone: 'ok' | 'neutral' | 'warn' | 'danger' } | null = null
  if (status === 'streaming') {
    // The run is still arriving: the buttons appear once the server has stored the preview.
    resolved = { text: 'Preparing the preview. Nothing has been executed.', tone: 'neutral' }
  } else if (!waiting) {
    if (status === 'cancelled') resolved = { text: 'Cancelled. Nothing was executed.', tone: 'neutral' }
    else if (status === 'failed') resolved = { text: 'Confirmed, but the action failed. See the result below.', tone: 'danger' }
    else if (status === 'denied') resolved = { text: 'Denied. Nothing was executed.', tone: 'danger' }
    else if (status === 'awaiting_approval') resolved = { text: 'Confirmed by you and submitted for approval. See the result below.', tone: 'ok' }
    else resolved = { text: 'Confirmed by you and executed. See the result below.', tone: 'ok' }
  } else if (expired) {
    resolved = { text: 'This preview has expired. Nothing was executed; ask again for a fresh preview.', tone: 'warn' }
  } else if (context?.interactive === false) {
    resolved = { text: 'This preview is no longer the latest turn. Nothing was executed.', tone: 'neutral' }
  }

  return (
    <section className={cx('overflow-hidden rounded-lg border-2 bg-panel', live ? 'border-violet/60' : 'border-line')} aria-label="Action preview" data-testid="confirmation-card">
      <div className={cx('flex flex-wrap items-center justify-between gap-2 px-3 py-2', live ? 'bg-violet-soft' : 'bg-bg')}>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <ShieldCheck className={cx('h-4 w-4 shrink-0', live ? 'text-violet' : 'text-fg-3')} aria-hidden />
          <h4 className="text-sm font-semibold text-fg">{block.title}</h4>
          {block.risk ? <RiskBadge risk={block.risk} /> : null}
        </div>
        <span className="text-xs font-medium text-fg-2">{live ? 'Preview: nothing has been executed' : 'Action preview'}</span>
      </div>
      <div className="space-y-3 px-3 py-3">
        {block.summary ? <p className="text-sm text-fg">{block.summary}</p> : null}
        {block.fields && block.fields.length > 0 ? (
          <dl className="grid grid-cols-1 gap-x-6 gap-y-2 xs:grid-cols-2">
            {block.fields.map((field, i) => (
              <div key={`${field.label}-${i}`} className="min-w-0">
                <dt className="text-xs text-fg-3">{field.label}</dt>
                <dd className="break-words text-sm text-fg">{byFormat(field.value, field.format)}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {block.lines ? <TableBlockView block={block.lines} embedded /> : null}
        {block.approval ? (
          <div className="rounded-md border border-line bg-bg px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-fg-2">
              Approval
              {block.approval.auto_approved ? <Badge tone="ok">Approved automatically by policy</Badge> : block.approval.required ? <Badge tone="warn">Required after you confirm</Badge> : <Badge tone="neutral">Not required</Badge>}
            </div>
            {block.approval.policy_rule ? (
              <div className="mt-1 text-sm text-fg">
                <span className="text-fg-3">Policy rule: </span>
                {block.approval.policy_rule}
              </div>
            ) : null}
            {block.approval.steps && block.approval.steps.length > 0 ? (
              <div className="mt-2">
                <ApprovalChain steps={block.approval.steps.map((s, i) => ({ ...s, position: i + 1, status: 'not_started' }))} />
              </div>
            ) : null}
            {block.approval.note ? <div className="mt-1.5 text-xs text-fg-2">{block.approval.note}</div> : null}
          </div>
        ) : null}
        {(block.warnings ?? []).map((warning, i) => (
          <div key={i} className="flex items-start gap-2 text-xs text-fg-2">
            <AlertTriangle className="mt-px h-3.5 w-3.5 shrink-0 text-warn" aria-hidden />
            {warning}
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-bg/60 px-3 py-2.5">
        {live ? (
          <>
            <span className="flex items-center gap-1.5 text-xs text-fg-3">
              <Clock className="h-3 w-3" aria-hidden />
              {block.confirmation?.expires_at ? `Expires ${dateTime(block.confirmation.expires_at)} UTC. ` : ''}
              Bound to exactly these values.
            </span>
            <div className="ml-auto flex items-center gap-2">
              <Button onClick={() => runId && context?.onCancel?.(runId)} loading={cancelling} disabled={confirming} icon={<Ban className="h-3.5 w-3.5" />}>
                Cancel
              </Button>
              <Button
                variant="agent"
                onClick={() => runId && token && context?.onConfirm?.(runId, token)}
                loading={confirming}
                disabled={cancelling || blocked}
                title={blocked ? 'The policy blocks this action' : undefined}
                icon={<Check className="h-3.5 w-3.5" />}
              >
                {block.approval?.required && !block.approval.auto_approved ? 'Confirm and submit for approval' : 'Confirm and execute'}
              </Button>
            </div>
          </>
        ) : (
          <span
            className={cx('flex items-center gap-1.5 text-sm', resolved?.tone === 'ok' ? 'text-ok' : resolved?.tone === 'danger' ? 'text-danger' : resolved?.tone === 'warn' ? 'text-warn' : 'text-fg-2')}
            data-testid="confirmation-resolved"
          >
            {resolved?.tone === 'ok' ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : resolved?.tone === 'danger' ? <XCircle className="h-4 w-4" aria-hidden /> : <Ban className="h-4 w-4" aria-hidden />}
            {resolved?.text ?? 'Nothing was executed.'}
          </span>
        )}
      </div>
    </section>
  )
}

export function RiskBadge({ risk }: { risk: string }) {
  const tone = risk === 'high' ? 'danger' : risk === 'medium' ? 'warn' : risk === 'low' ? 'info' : 'neutral'
  const text = risk === 'read' ? 'Read only' : `${toLabel(risk)} risk`
  return <Badge tone={tone}>{text}</Badge>
}

/* ---------- approval_status ---------- */

export function ApprovalStatusBlockView({ block, context }: { block: ApprovalStatusBlock; context?: BlockContext }) {
  const live = context?.liveApproval && context.liveApproval.request_id === block.request_id ? context.liveApproval : block
  const pending = live.status === 'pending'
  return (
    <BlockShell
      title={
        <span className="flex flex-wrap items-center gap-2">
          Approval {live.number}
          <StatusBadge status={live.status} text={pending ? 'Awaiting approval' : live.auto_approved ? 'Approved automatically' : undefined} />
        </span>
      }
      actions={live.link ? <ModuleLink link={live.link} onNavigate={context?.onNavigate} /> : null}
    >
      <div className="space-y-2.5 px-3 py-2.5">
        <div className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm xs:grid-cols-2">
          {live.title ? (
            <div className="min-w-0">
              <div className="text-xs text-fg-3">Request</div>
              <div className="break-words text-fg">{live.title}</div>
            </div>
          ) : null}
          {live.amount !== null && live.amount !== undefined ? (
            <div>
              <div className="text-xs text-fg-3">Amount</div>
              <div className="nums text-fg">{money(live.amount)}</div>
            </div>
          ) : null}
          {live.policy_rule ? (
            <div className="min-w-0 xs:col-span-2">
              <div className="text-xs text-fg-3">Policy rule</div>
              <div className="text-fg">{live.policy_rule}</div>
            </div>
          ) : null}
        </div>
        {pending && live.waiting_for && live.waiting_for.length > 0 ? (
          <div className="rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-sm text-fg">
            Waiting for {live.waiting_for.join(', ')}
            {live.waiting_for_role ? ` (${live.waiting_for_role})` : ''}. It has not taken effect yet.
          </div>
        ) : null}
        <ApprovalChain steps={live.steps ?? []} autoApproved={live.auto_approved} />
      </div>
    </BlockShell>
  )
}

/* ---------- question ---------- */

export function QuestionBlockView({ block, context }: { block: QuestionBlock; context?: BlockContext }) {
  const canAnswer = context?.interactive !== false && context?.runStatus === 'needs_input' && Boolean(context?.onAnswer && context?.runId)
  return (
    <section className="rounded-lg border border-accent/30 bg-accent-soft/50 px-3 py-2.5" aria-label="Question from the agent">
      <div className="text-sm font-medium text-fg">{block.prompt}</div>
      {block.options && block.options.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {block.options.map((option, i) => (
            <button
              key={i}
              type="button"
              disabled={!canAnswer}
              title={option.description}
              onClick={() => context?.onAnswer?.(option.label, { run_id: context.runId as string, field: block.field, value: option.value, label: option.label })}
              className="rounded-md border border-accent/40 bg-panel px-2.5 py-1.5 text-left text-sm text-fg transition-colors hover:border-accent hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-60"
            >
              {option.label}
              {option.description ? <span className="block text-xs text-fg-3">{option.description}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
      <div className="mt-1.5 text-xs text-fg-3">
        {canAnswer ? (block.free_text || !block.options?.length ? 'Type your answer below.' : 'Choose one, or type your answer below.') : 'This question has been answered or is no longer open.'}
      </div>
    </section>
  )
}

/* ---------- dispatcher ---------- */

export function BlockView({ block, context }: { block: ResultBlock; context?: BlockContext }) {
  switch (block.type) {
    case 'kpis':
      return <KpisBlockView block={block} />
    case 'table':
      return <TableBlockView block={block} context={context} />
    case 'chart':
      return <ChartBlockView block={block} />
    case 'comparison':
      return <ComparisonBlockView block={block} context={context} />
    case 'record':
      return <RecordBlockView block={block} context={context} />
    case 'report':
      return <ReportBlockView block={block} />
    case 'notice':
      return <NoticeBlockView block={block} context={context} />
    case 'action_preview':
      return <ConfirmationCard block={block} context={context} />
    case 'approval_status':
      return <ApprovalStatusBlockView block={block} context={context} />
    case 'question':
      return <QuestionBlockView block={block} context={context} />
    default:
      // A block type this version does not know: say so instead of dropping it silently.
      return (
        <div className="rounded-lg border border-dashed border-line-strong px-3 py-2 text-xs text-fg-3">
          This result type ({String((block as { type?: string }).type)}) cannot be displayed by this version of the app.
        </div>
      )
  }
}
