import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import { api, errorMessage } from '../api/client'
import type { DemoUser, Health, SessionInfo } from '../api/types'
import { Avatar, Badge, Spinner, cx } from '../components/ui'
import { ErrorState } from '../components/states'
import { resetSession } from '../state/session'

export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className="shrink-0">
      <rect width="32" height="32" rx="7" fill="#101D40" />
      <rect x="7" y="7" width="8" height="8" rx="2" fill="#3B82F6" />
      <rect x="17" y="7" width="8" height="8" rx="2" fill="#8B5CF6" />
      <rect x="7" y="17" width="8" height="8" rx="2" fill="#8B5CF6" opacity=".55" />
      <rect x="17" y="17" width="8" height="8" rx="2" fill="#3B82F6" opacity=".55" />
    </svg>
  )
}

export function Wordmark({ tone = 'dark', size = 28 }: { tone?: 'dark' | 'light'; size?: number }) {
  return (
    <span className="inline-flex items-center gap-2">
      <Mark size={size} />
      <span className={cx('text-[15px] font-semibold tracking-tight', tone === 'dark' ? 'text-white' : 'text-fg')}>
        Enterprise<span className={tone === 'dark' ? 'text-[#A5B4FC]' : 'text-violet'}>OS</span>
      </span>
    </span>
  )
}

/** Signs in as a demo user and resets every cached answer of the previous user. */
export function useSignIn() {
  const client = useQueryClient()
  return async (userId: string) => {
    const session = await api.post<SessionInfo>('/api/auth/login', { user_id: userId })
    resetSession(client, session)
    return session
  }
}

export function DemoUserList({ onPick, busyId, currentId }: { onPick: (user: DemoUser) => void; busyId: string | null; currentId?: string | null }) {
  const users = useQuery({ queryKey: ['demo-users'], queryFn: () => api.get<DemoUser[]>('/api/auth/users'), staleTime: 60_000 })
  if (users.isLoading)
    return (
      <div className="flex justify-center py-8">
        <Spinner />
      </div>
    )
  if (users.error) return <ErrorState error={users.error} onRetry={() => users.refetch()} />
  return (
    <ul className="grid gap-2 sm:grid-cols-2" data-testid="demo-users">
      {(users.data ?? []).map((user) => (
        <li key={user.id}>
          <button
            type="button"
            disabled={busyId !== null}
            onClick={() => onPick(user)}
            data-user={user.id}
            className={cx(
              'group flex w-full items-center gap-3 rounded-lg border bg-panel px-3 py-2.5 text-left transition-colors hover:border-accent hover:bg-accent-soft/40 disabled:opacity-60',
              user.id === currentId ? 'border-accent' : 'border-line',
            )}
          >
            <Avatar name={user.name} size={36} />
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2 text-sm font-semibold text-fg">
                <span className="truncate">{user.name}</span>
                {user.id === currentId ? <Badge tone="info">Signed in</Badge> : null}
              </span>
              <span className="block truncate text-xs text-fg-2">
                {user.role_name}
                {user.department ? `, ${user.department}` : ''}
              </span>
              <span className="block truncate text-xs text-fg-3">{user.title}</span>
            </span>
            {busyId === user.id ? <Spinner /> : <ArrowRight className="h-4 w-4 shrink-0 text-fg-3 transition-transform group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden />}
          </button>
        </li>
      ))}
    </ul>
  )
}

export default function SignIn() {
  const signIn = useSignIn()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/api/health') })

  const pick = async (user: DemoUser) => {
    setBusy(user.id)
    setError(null)
    try {
      await signIn(user.id)
    } catch (err) {
      setError(errorMessage(err))
      setBusy(null)
    }
  }

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <div className="relative flex flex-col justify-between overflow-hidden bg-nav px-6 py-6 text-nav-fg lg:w-[42%] lg:px-10 lg:py-10">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-60"
          style={{
            backgroundImage: 'linear-gradient(rgb(var(--nav-line) / 0.55) 1px, transparent 1px), linear-gradient(90deg, rgb(var(--nav-line) / 0.55) 1px, transparent 1px)',
            backgroundSize: '44px 44px',
            maskImage: 'linear-gradient(160deg, black 0%, transparent 72%)',
            WebkitMaskImage: 'linear-gradient(160deg, black 0%, transparent 72%)',
          }}
        />
        <div className="relative">
          <Wordmark size={32} />
        </div>
        <div className="relative mt-8 max-w-[30rem] lg:mt-0">
          <h1 className="text-2xl font-semibold leading-tight tracking-tight text-white lg:text-[2rem] lg:leading-[1.15]">The Operating System for Intelligent Enterprises.</h1>
          <p className="mt-3 text-sm leading-relaxed text-nav-dim lg:text-base">
            Finance, HR, procurement, operations, sales and projects in one place, with one agent that works under the same permissions and approval rules as the person using it.
          </p>
          <ul className="mt-6 hidden space-y-2 text-sm text-nav-fg lg:block">
            <li className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#A5B4FC]" aria-hidden />
              The agent shows its plan and waits for your confirmation before it changes a record.
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#A5B4FC]" aria-hidden />
              Approvals are enforced on the server. Nobody approves their own request.
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#A5B4FC]" aria-hidden />
              Simulated integrations are labelled as simulated wherever they appear.
            </li>
          </ul>
        </div>
        <div className="relative mt-6 text-xs text-nav-dim lg:mt-0">
          {health.data ? `Version ${health.data.version}. ${health.data.engine_label}.` : 'Connecting to the server.'}
        </div>
      </div>
      <main className="flex flex-1 items-center justify-center bg-bg px-4 py-8 sm:px-8">
        <div className="w-full max-w-[640px]">
          <h2 className="text-xl font-semibold tracking-tight text-fg">Sign in to the demo</h2>
          <p className="mt-1 text-sm text-fg-2">
            Choose a person from NovaTech Solutions, a fictional company. Each role sees and may do different things, and the server enforces it.
          </p>
          <div className="mt-5">
            <DemoUserList onPick={(user) => void pick(user)} busyId={busy} />
          </div>
          {error ? (
            <div className="mt-3 rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-fg" role="alert">
              {error}
            </div>
          ) : null}
          <p className="mt-5 rounded-md border border-line bg-panel px-3 py-2 text-xs text-fg-2">
            Demo sign-in has no passwords. In production this screen is replaced by single sign-on (SSO/OIDC). All people, companies and figures in the demo are fictional.
          </p>
        </div>
      </main>
    </div>
  )
}
