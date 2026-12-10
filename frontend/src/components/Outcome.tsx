import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Clock, FileEdit, ShieldAlert } from 'lucide-react'
import { ApiError, errorMessage } from '../api/client'
import type { ActionOutcome, Approval } from '../api/types'
import { ApprovalChain } from '../agent/blocks'
import { invalidateAfterAgent } from '../agent/useConversation'
import { useToast } from './overlays'
import { cx } from './ui'

export interface OutcomeInfo {
  title: string
  tone: 'ok' | 'warn' | 'info'
}

/** What a write really did, in the backend's four outcomes. */
export function describeOutcome(outcome: string): OutcomeInfo {
  switch (outcome) {
    case 'executed':
      return { title: 'Executed', tone: 'ok' }
    case 'auto_approved':
      return { title: 'Executed: approved automatically by policy', tone: 'ok' }
    case 'submitted_for_approval':
      return { title: 'Submitted for approval', tone: 'warn' }
    case 'drafted':
      return { title: 'Draft saved', tone: 'info' }
    default:
      return { title: outcome.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), tone: 'info' }
  }
}

export function isOutcome(value: unknown): value is ActionOutcome {
  return Boolean(value) && typeof value === 'object' && typeof (value as ActionOutcome).outcome === 'string' && typeof (value as ActionOutcome).message === 'string'
}

/** Shows exactly what the backend reported: executed, submitted for approval (to whom, under which rule), or drafted. */
export function OutcomeBanner({ outcome, className }: { outcome: ActionOutcome; className?: string }) {
  const info = describeOutcome(outcome.outcome)
  const approval = outcome.approval as Approval | null | undefined
  return (
    <div
      className={cx('rounded-md border px-3 py-2.5 text-sm', info.tone === 'ok' ? 'border-ok/25 bg-ok-soft' : info.tone === 'warn' ? 'border-warn/30 bg-warn-soft' : 'border-accent/20 bg-accent-soft', className)}
      role="status"
      data-testid="outcome-banner"
      data-outcome={outcome.outcome}
    >
      <div className="flex items-start gap-2">
        {info.tone === 'ok' ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" aria-hidden /> : info.tone === 'warn' ? <Clock className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden /> : <FileEdit className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden />}
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-fg">{info.title}</div>
          <div className="text-fg-2">{outcome.message}</div>
          {approval && outcome.outcome === 'submitted_for_approval' ? (
            <div className="mt-2 space-y-1.5 border-t border-warn/20 pt-2">
              {approval.waiting_for && approval.waiting_for.length > 0 ? (
                <div>
                  <span className="text-fg-3">Waiting for: </span>
                  <span className="font-medium text-fg">{approval.waiting_for.join(', ')}</span>
                  {approval.waiting_for_role ? <span className="text-fg-2"> ({approval.waiting_for_role})</span> : null}
                </div>
              ) : null}
              {approval.policy_rule ? (
                <div>
                  <span className="text-fg-3">Policy rule: </span>
                  {approval.policy_rule}
                </div>
              ) : null}
              <Link to={`/approvals?request=${approval.id}`} className="inline-block font-medium text-accent-text hover:underline">
                Open {approval.number} in the Approval Center
              </Link>
            </div>
          ) : approval && approval.policy_rule ? (
            <div className="mt-1 text-xs text-fg-2">Policy rule: {approval.policy_rule}</div>
          ) : null}
        </div>
      </div>
    </div>
  )
}

/** A failed write: a denial names the missing permission; a business-rule refusal shows the backend's message. */
export function ErrorBanner({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null
  const denied = error instanceof ApiError && error.isNoAccess
  return (
    <div className={cx('flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm', className)} role="alert" data-testid="error-banner">
      {denied ? <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden />}
      <div className="min-w-0">
        <div className="font-semibold text-fg">{denied ? 'Denied' : error instanceof ApiError && error.status === 409 ? 'Not allowed in the current state' : error instanceof ApiError && error.status === 422 ? 'Check the values' : 'This did not go through'}</div>
        <div className="text-fg-2">
          {errorMessage(error)}
          {denied && (error as ApiError).permission ? (
            <>
              {' '}
              Missing permission: <code className="rounded bg-panel px-1 font-mono text-xs">{(error as ApiError).permission}</code>
            </>
          ) : null}
        </div>
        <div className="mt-0.5 text-xs text-fg-3">Nothing was changed.</div>
      </div>
    </div>
  )
}

interface WriteOptions<TResult> {
  /** Toast title for results that are not an ActionOutcome. */
  success?: string | ((result: TResult) => string)
  successBody?: (result: TResult) => string | undefined
  onSuccess?: (result: TResult) => void
  /** Keep quiet on success (the caller shows the outcome itself). */
  silent?: boolean
}

/**
 * A write to the API. Success is announced only after the backend confirmed it, using the backend's own
 * message; every cached list and dashboard is then refreshed.
 */
export function useWrite<TVars, TResult>(fn: (vars: TVars) => Promise<TResult>, options: WriteOptions<TResult> = {}) {
  const client = useQueryClient()
  const toast = useToast()
  const [outcome, setOutcome] = useState<ActionOutcome | null>(null)
  const mutation = useMutation({
    mutationFn: fn,
    onMutate: () => setOutcome(null),
    onSuccess: (result) => {
      invalidateAfterAgent(client)
      if (isOutcome(result)) {
        setOutcome(result)
        const info = describeOutcome(result.outcome)
        if (!options.silent) {
          if (info.tone === 'warn') toast.warning(info.title, result.message)
          else toast.success(info.title, result.message)
        }
      } else if (!options.silent && options.success) {
        toast.success(typeof options.success === 'function' ? options.success(result) : options.success, options.successBody?.(result))
      }
      options.onSuccess?.(result)
    },
  })
  return { ...mutation, outcome, clearOutcome: () => setOutcome(null) }
}

/** The approval request attached to a record: status, rule and chain. */
export function ApprovalSummary({ approval, children }: { approval: Approval; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-line bg-bg px-3 py-2.5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link to={`/approvals?request=${approval.id}`} className="font-medium text-accent-text hover:underline">
          {approval.number}
        </Link>
        <span className="text-xs text-fg-2">
          {approval.status === 'pending' && approval.waiting_for && approval.waiting_for.length > 0 ? `Waiting for ${approval.waiting_for.join(', ')}` : approval.auto_approved ? 'Approved automatically by policy' : approval.status.replace(/_/g, ' ')}
        </span>
      </div>
      {approval.policy_rule ? <div className="mt-1 text-xs text-fg-2">Policy rule: {approval.policy_rule}</div> : null}
      <div className="mt-2">
        <ApprovalChain steps={(approval.steps ?? []).map((s) => ({ ...s, role_name: s.role_name, decided_by_name: s.decided_by_name }))} autoApproved={approval.auto_approved} />
      </div>
      {children}
    </div>
  )
}
