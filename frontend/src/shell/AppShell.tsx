import { Suspense, useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, Building2, Check, CheckCheck, ChevronsUpDown, Lock, LogOut, Menu, Plus, Search, Sparkles, UserRoundCog, X } from 'lucide-react'
import { api, errorMessage } from '../api/client'
import type { ApprovalCounts, Company, DemoUser, ModelStatus, NotificationList, SessionInfo } from '../api/types'
import { dateTime } from '../lib/format'
import { NAV } from '../lib/nav'
import { useDock } from '../state/dock'
import { resetSession, useSession } from '../state/session'
import { AgentDock } from '../agent/AgentDock'
import { EngineChip } from '../agent/RunTrace'
import { Avatar, Button, Field, IconButton, Input, Spinner, cx } from '../components/ui'
import { Dialog, Popover, useToast } from '../components/overlays'
import { LoadingBlock } from '../components/states'
import { CommandPalette } from './CommandPalette'
import { DemoUserList, Wordmark, useSignIn } from './SignIn'

/* ---------- company selector ---------- */

function CompanySelector({ onDone }: { onDone?: () => void }) {
  const { session } = useSession()
  const client = useQueryClient()
  const navigate = useNavigate()
  const toast = useToast()
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')

  const applySession = (next: SessionInfo) => {
    resetSession(client, next)
    navigate('/')
    onDone?.()
  }
  const switchCompany = useMutation({
    mutationFn: (companyId: string) => api.post<SessionInfo>('/api/auth/switch-company', { company_id: companyId }),
    onSuccess: applySession,
    onError: (error) => toast.error('Could not switch company', errorMessage(error)),
  })
  const create = useMutation({
    mutationFn: async () => {
      const company = await api.post<Company>('/api/companies', { name: name.trim() })
      return api.post<SessionInfo>('/api/auth/switch-company', { company_id: company.id })
    },
    onSuccess: (next) => {
      setCreating(false)
      setName('')
      toast.success('Company created', `${next.company.name} is an empty workspace. You are its Administrator.`)
      applySession(next)
    },
    onError: (error) => toast.error('Could not create the company', errorMessage(error)),
  })

  return (
    <>
      <Popover
        align="left"
        width={264}
        className="w-full"
        trigger={({ toggle, open }) => (
          <button
            type="button"
            onClick={toggle}
            aria-haspopup="menu"
            aria-expanded={open}
            aria-label={`Company: ${session.company.name}`}
            data-testid="company-selector"
            className="flex w-full items-center gap-2.5 rounded-lg border border-nav-line bg-nav-2/60 px-2.5 py-2 text-left transition-colors hover:bg-nav-2"
          >
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-accent/90 text-xs font-semibold text-white">{session.company.name.slice(0, 2).toUpperCase()}</span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium text-white">{session.company.name}</span>
              <span className="block truncate text-2xs text-nav-dim">{session.company.is_demo ? 'Demo company (fictional data)' : 'Company workspace'}</span>
            </span>
            <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-nav-dim" aria-hidden />
          </button>
        )}
      >
        {(close) => (
          <div className="py-1" role="menu">
            <div className="px-3 py-1.5 text-xs font-medium text-fg-3">Companies</div>
            {session.companies.map((company) => (
              <button
                key={company.id}
                type="button"
                role="menuitem"
                disabled={switchCompany.isPending}
                onClick={() => {
                  close()
                  if (company.id !== session.company.id) switchCompany.mutate(company.id)
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-fg hover:bg-sunken"
              >
                <Building2 className="h-3.5 w-3.5 shrink-0 text-fg-3" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{company.name}</span>
                  <span className="block truncate text-xs text-fg-3">{company.role_name ?? 'Member'}</span>
                </span>
                {company.id === session.company.id ? <Check className="h-3.5 w-3.5 text-accent" aria-label="Active" /> : null}
              </button>
            ))}
            <div className="my-1 border-t border-line" />
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                close()
                setCreating(true)
              }}
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-fg hover:bg-sunken"
            >
              <Plus className="h-3.5 w-3.5 text-fg-3" aria-hidden />
              New company
            </button>
          </div>
        )}
      </Popover>
      {creating ? (
        <Dialog
          title="New company"
          description="Creates an empty workspace. You become its Administrator; no demo data is copied."
          onClose={() => setCreating(false)}
          width={440}
          footer={
            <>
              <Button onClick={() => setCreating(false)}>Cancel</Button>
              <Button variant="primary" loading={create.isPending} disabled={name.trim().length < 2} onClick={() => create.mutate()}>
                Create company
              </Button>
            </>
          }
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (name.trim().length >= 2) create.mutate()
            }}
          >
            <Field label="Company name" required>
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Company name" maxLength={80} />
            </Field>
          </form>
        </Dialog>
      ) : null}
    </>
  )
}

/* ---------- user menu ---------- */

function UserMenu() {
  const { session, signOut } = useSession()
  const signIn = useSignIn()
  const navigate = useNavigate()
  const toast = useToast()
  const [switching, setSwitching] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)

  const pick = async (user: DemoUser) => {
    if (user.id === session.user.id) {
      setSwitching(false)
      return
    }
    setBusy(user.id)
    try {
      await signIn(user.id)
      setSwitching(false)
      navigate('/')
      toast.info(`Signed in as ${user.name}`, `${user.role_name}${user.department ? `, ${user.department}` : ''}`)
    } catch (error) {
      toast.error('Could not switch user', errorMessage(error))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="border-t border-nav-line p-2.5">
      <div className="flex items-center gap-2.5 px-1 py-1">
        <Avatar name={session.user.name} size={32} className="bg-nav-2 text-white" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium text-white" data-testid="current-user">
            {session.user.name}
          </div>
          <div className="truncate text-2xs text-nav-dim">
            {session.user.role_name}
            {session.user.department ? `, ${session.user.department}` : ''}
          </div>
        </div>
        <IconButton label="Sign out" tone="dark" onClick={() => void signOut()}>
          <LogOut className="h-4 w-4" />
        </IconButton>
      </div>
      <button
        type="button"
        onClick={() => setSwitching(true)}
        data-testid="switch-user"
        className="mt-1.5 flex w-full items-center justify-center gap-1.5 rounded-md border border-nav-line px-2 py-1.5 text-xs font-medium text-nav-fg transition-colors hover:bg-nav-2"
      >
        <UserRoundCog className="h-3.5 w-3.5" aria-hidden />
        Switch user
      </button>
      {switching ? (
        <Dialog title="Switch user" description="Sign in as another demo person to see what their role may see and do. Demo sign-in has no passwords." onClose={() => setSwitching(false)} width={680}>
          <DemoUserList onPick={(user) => void pick(user)} busyId={busy} currentId={session.user.id} />
        </Dialog>
      ) : null}
    </div>
  )
}

/* ---------- sidebar ---------- */

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { can } = useSession()
  const counts = useQuery({ queryKey: ['/api/approvals/counts'], queryFn: () => api.get<ApprovalCounts>('/api/approvals/counts'), staleTime: 15_000 })
  const toDecide = counts.data?.to_decide ?? 0
  return (
    <div className="flex h-full min-h-0 flex-col bg-nav text-nav-fg">
      <div className="flex h-[52px] shrink-0 items-center px-4">
        <Wordmark />
      </div>
      <div className="px-2.5 pb-2">
        <CompanySelector onDone={onNavigate} />
      </div>
      <nav className="nav-scroll min-h-0 flex-1 overflow-y-auto px-2.5 py-1" aria-label="Main">
        <ul className="space-y-px">
          {NAV.map((item) => {
            const allowed = item.permissions.length === 0 || can(...item.permissions)
            const Icon = item.icon
            if (!allowed) {
              return (
                <li key={item.key}>
                  <span
                    aria-disabled="true"
                    title={`Not available to your role. ${item.lockedReason}.`}
                    data-nav={item.key}
                    data-locked="true"
                    className="flex cursor-not-allowed items-center gap-2.5 rounded-md px-2.5 py-[7px] text-sm text-nav-dim/60"
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden />
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    <Lock className="h-3 w-3 shrink-0" aria-label="Locked" />
                  </span>
                </li>
              )
            }
            return (
              <li key={item.key}>
                <NavLink
                  to={item.to}
                  end={item.to === '/'}
                  onClick={onNavigate}
                  data-nav={item.key}
                  className={({ isActive }) =>
                    cx(
                      'relative flex items-center gap-2.5 rounded-md px-2.5 py-[7px] text-sm transition-colors',
                      isActive ? 'bg-nav-2 font-medium text-white' : 'text-nav-fg/85 hover:bg-nav-2/60 hover:text-white',
                      item.key === 'agent' && !isActive && 'text-[#C4B5FD] hover:text-[#DDD6FE]',
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive ? <span className={cx('absolute -left-2.5 top-1.5 h-[22px] w-[3px] rounded-r', item.key === 'agent' ? 'bg-violet' : 'bg-accent')} aria-hidden /> : null}
                      <Icon className="h-4 w-4 shrink-0" aria-hidden />
                      <span className="min-w-0 flex-1 truncate">{item.label}</span>
                      {item.key === 'approvals' && toDecide > 0 ? (
                        <span className="nums rounded-full bg-accent px-1.5 text-2xs font-semibold text-white" title={`${toDecide} waiting for your decision`}>
                          {toDecide}
                        </span>
                      ) : null}
                    </>
                  )}
                </NavLink>
              </li>
            )
          })}
        </ul>
      </nav>
      <UserMenu />
    </div>
  )
}

/* ---------- notifications ---------- */

function Notifications() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const list = useQuery({ queryKey: ['/api/notifications'], queryFn: () => api.get<NotificationList>('/api/notifications', { limit: 30 }), refetchInterval: 60_000 })
  const readAll = useMutation({
    mutationFn: () => api.post<NotificationList>('/api/notifications/read-all'),
    onSuccess: (data) => client.setQueryData(['/api/notifications'], data),
  })
  const readOne = useMutation({
    mutationFn: (id: string) => api.post<NotificationList>(`/api/notifications/${id}/read`),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['/api/notifications'] }),
  })
  const unread = list.data?.unread ?? 0
  return (
    <Popover
      width={360}
      trigger={({ toggle, open }) => (
        <button type="button" onClick={toggle} aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} aria-expanded={open} data-testid="notifications" className="relative inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-2 hover:bg-sunken hover:text-fg">
          <Bell className="h-4 w-4" />
          {unread > 0 ? <span className="nums absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-semibold text-white">{unread}</span> : null}
        </button>
      )}
    >
      {(close) => (
        <div>
          <div className="flex items-center justify-between border-b border-line px-3 py-2">
            <span className="text-sm font-semibold text-fg">Notifications</span>
            <Button size="sm" variant="ghost" disabled={unread === 0 || readAll.isPending} icon={<CheckCheck className="h-3.5 w-3.5" />} onClick={() => readAll.mutate()}>
              Mark all read
            </Button>
          </div>
          <div className="scroll-thin max-h-[380px] overflow-y-auto">
            {list.isLoading ? (
              <LoadingBlock rows={3} />
            ) : (list.data?.items ?? []).length === 0 ? (
              <div className="px-3 py-8 text-center text-sm text-fg-3">Nothing needs your attention right now.</div>
            ) : (
              <ul>
                {(list.data?.items ?? []).map((n) => (
                  <li key={n.id} className="border-b border-line/70 last:border-0">
                    <button
                      type="button"
                      className={cx('flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-sunken', !n.read_at && 'bg-accent-soft/40')}
                      onClick={() => {
                        if (!n.read_at) readOne.mutate(n.id)
                        if (n.link) {
                          close()
                          navigate(n.link)
                        }
                      }}
                    >
                      <span className={cx('mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full', n.read_at ? 'bg-transparent' : 'bg-accent')} aria-hidden />
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-medium text-fg">{n.title}</span>
                        {n.body ? <span className="block text-xs text-fg-2">{n.body}</span> : null}
                        <span className="block text-2xs text-fg-3">{dateTime(n.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Popover>
  )
}

/* ---------- top bar ---------- */

function TopBar({ onMenu, onSearch }: { onMenu: () => void; onSearch: () => void }) {
  const dock = useDock()
  const location = useLocation()
  const model = useQuery({ queryKey: ['/api/settings/model'], queryFn: () => api.get<ModelStatus>('/api/settings/model'), staleTime: 30_000 })
  const onAgentPage = location.pathname.startsWith('/agent')
  return (
    <div className="flex h-[52px] shrink-0 items-center gap-2 border-b border-line bg-panel px-3 sm:px-4">
      <IconButton label="Open navigation" className="lg:hidden" onClick={onMenu}>
        <Menu className="h-4 w-4" />
      </IconButton>
      <button
        type="button"
        onClick={onSearch}
        data-testid="open-search"
        className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-md border border-line-strong bg-bg px-2.5 text-left text-sm text-fg-3 transition-colors hover:border-fg-3/60 sm:max-w-[380px]"
      >
        <Search className="h-3.5 w-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1 truncate">Search records, pages, or ask the agent</span>
        <kbd className="hidden shrink-0 rounded border border-line bg-panel px-1 font-sans text-2xs text-fg-3 sm:inline">Ctrl K</kbd>
      </button>
      <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
        <span className="hidden md:inline-flex">{model.data ? <EngineChip engine={model.data.engine} label={model.data.label} model={model.data.active?.model} /> : <Spinner />}</span>
        <Notifications />
        {onAgentPage ? null : (
          <Button variant="agent" icon={<Sparkles className="h-3.5 w-3.5" />} onClick={() => dock.setOpen(!dock.open)} aria-pressed={dock.open} data-testid="ask-agent-button">
            <span className="hidden xs:inline">Ask agent</span>
            <span className="xs:hidden">Ask</span>
          </Button>
        )}
      </div>
    </div>
  )
}

/* ---------- shell ---------- */

export default function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const location = useLocation()
  const { session } = useSession()

  useEffect(() => setMenuOpen(false), [location.pathname])
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSearchOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  return (
    <div className="flex h-screen overflow-hidden bg-bg">
      <aside className="hidden w-[248px] shrink-0 lg:block">
        <Sidebar />
      </aside>
      {menuOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 animate-fade-in bg-nav/50" onClick={() => setMenuOpen(false)} aria-hidden />
          <div className="absolute inset-y-0 left-0 w-[272px] max-w-[86vw] animate-slide-left shadow-pop" role="dialog" aria-label="Navigation">
            <Sidebar onNavigate={() => setMenuOpen(false)} />
            <button type="button" aria-label="Close navigation" className="absolute right-2 top-3 rounded-md p-1.5 text-nav-dim hover:bg-nav-2 hover:text-white" onClick={() => setMenuOpen(false)}>
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      ) : null}
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setMenuOpen(true)} onSearch={() => setSearchOpen(true)} />
        {!session.company.is_demo ? null : (
          <div className="sr-only" data-testid="demo-flag">
            Demo data: fictional company
          </div>
        )}
        <div className="flex min-h-0 flex-1">
          <main className="scroll-thin min-w-0 flex-1 overflow-y-auto" id="main">
            <Suspense fallback={<LoadingBlock rows={6} className="p-6" />}>
              <Outlet />
            </Suspense>
          </main>
          <AgentDock />
        </div>
      </div>
      {searchOpen ? <CommandPalette onClose={() => setSearchOpen(false)} /> : null}
    </div>
  )
}

