import type { ReactNode } from 'react'
import { AlertTriangle, Inbox, Lock, RefreshCw } from 'lucide-react'
import { ApiError, errorMessage } from '../api/client'
import { Button, Skeleton, cx } from './ui'

export function EmptyState({ title, body, action, icon, compact }: { title: string; body?: ReactNode; action?: ReactNode; icon?: ReactNode; compact?: boolean }) {
  return (
    <div className={cx('flex flex-col items-center justify-center px-4 text-center', compact ? 'py-6' : 'py-12')}>
      <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-full bg-sunken text-fg-3">{icon ?? <Inbox className="h-4 w-4" />}</div>
      <div className="text-sm font-medium text-fg">{title}</div>
      {body ? <div className="mt-1 max-w-[52ch] text-sm text-fg-2">{body}</div> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  )
}

/** The backend said 403: say so plainly and name the missing permission. */
export function NoAccess({ permission, message, compact }: { permission?: string | null; message?: string | null; compact?: boolean }) {
  return (
    <div className={cx('flex flex-col items-center justify-center px-4 text-center', compact ? 'py-6' : 'py-12')} role="alert">
      <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-full bg-sunken text-fg-2">
        <Lock className="h-4 w-4" />
      </div>
      <div className="text-sm font-semibold text-fg">You don&apos;t have access to this</div>
      <div className="mt-1 max-w-[56ch] text-sm text-fg-2">
        {message ?? 'Your role is not allowed to open this.'}
        {permission ? (
          <>
            {' '}
            Missing permission: <code className="rounded bg-sunken px-1 py-px font-mono text-xs text-fg">{permission}</code>
          </>
        ) : null}
      </div>
      <div className="mt-1 text-xs text-fg-3">The server decides this, and the refusal is recorded in the audit log.</div>
    </div>
  )
}

export function ErrorState({ error, onRetry, compact }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  if (error instanceof ApiError && error.isNoAccess) return <NoAccess permission={error.permission} message={error.message} compact={compact} />
  return (
    <div className={cx('flex flex-col items-center justify-center px-4 text-center', compact ? 'py-6' : 'py-12')} role="alert">
      <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-full bg-danger-soft text-danger">
        <AlertTriangle className="h-4 w-4" />
      </div>
      <div className="text-sm font-medium text-fg">This could not be loaded</div>
      <div className="mt-1 max-w-[56ch] text-sm text-fg-2">{errorMessage(error)}</div>
      {onRetry ? (
        <Button className="mt-3" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  )
}

/** A widget the dashboard endpoint marked `allowed: false`. */
export function RestrictedTile({ title, reason, className }: { title: string; reason?: string | null; className?: string }) {
  return (
    <div className={cx('flex min-h-[96px] flex-col justify-center rounded-lg border border-dashed border-line-strong bg-sunken/60 p-3.5', className)}>
      <div className="flex items-center gap-1.5 text-xs text-fg-3">
        <Lock className="h-3 w-3" aria-hidden />
        {title}
      </div>
      <div className="mt-1 text-sm font-medium text-fg-2">Restricted for your role</div>
      {reason ? <div className="mt-0.5 text-xs text-fg-3">{reason}</div> : null}
    </div>
  )
}

export function LoadingBlock({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div className={cx('space-y-2.5 p-4', className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className={cx('h-4', i % 3 === 0 ? 'w-2/3' : i % 3 === 1 ? 'w-full' : 'w-5/6')} />
      ))}
    </div>
  )
}

interface QueryLike<T> {
  data: T | undefined
  error: unknown
  isLoading: boolean
  refetch: () => unknown
}

/** Renders loading, error (including the 403 no-access state) or the data. */
export function QueryView<T>({ query, children, rows, compact }: { query: QueryLike<T>; children: (data: T) => ReactNode; rows?: number; compact?: boolean }) {
  if (query.isLoading) return <LoadingBlock rows={rows} />
  if (query.error) return <ErrorState error={query.error} onRetry={() => query.refetch()} compact={compact} />
  if (query.data === undefined) return <LoadingBlock rows={rows} />
  return <>{children(query.data)}</>
}
