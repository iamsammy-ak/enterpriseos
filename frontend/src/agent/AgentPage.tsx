import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, History, MessageSquarePlus, Pencil, Trash2, Wrench, X } from 'lucide-react'
import { api, errorMessage } from '../api/client'
import type { Conversation, ToolCatalogue } from '../api/types'
import { dateTime } from '../lib/format'
import { NAV } from '../lib/nav'
import { useHealth, useSession } from '../state/session'
import { Button, IconButton, Input, LocalTabs, StatusBadge, cx } from '../components/ui'
import { ConfirmDialog, Dialog, Drawer, useToast } from '../components/overlays'
import { EmptyState, ErrorState, LoadingBlock } from '../components/states'
import { SuggestedPrompts, Thread } from './Conversation'
import { EngineChip } from './RunTrace'
import { RiskBadge } from './blocks'
import { useConversation } from './useConversation'

const PROMPT_MODULES = ['agent', 'finance', 'hr', 'procurement', 'operations', 'projects', 'sales', 'approvals', 'integrations', 'workflows'] as const

function HistoryList({ activeId, onPick, onNew }: { activeId: string | null; onPick: (id: string) => void; onNew: () => void }) {
  const client = useQueryClient()
  const toast = useToast()
  const list = useQuery({ queryKey: ['agent', 'conversations'], queryFn: () => api.get<Conversation[]>('/api/agent/conversations') })
  const [renaming, setRenaming] = useState<Conversation | null>(null)
  const [deleting, setDeleting] = useState<Conversation | null>(null)
  const [title, setTitle] = useState('')
  const rename = useMutation({
    mutationFn: (c: Conversation) => api.patch<Conversation>(`/api/agent/conversations/${c.id}`, { title }),
    onSuccess: () => {
      setRenaming(null)
      void client.invalidateQueries({ queryKey: ['agent', 'conversations'] })
    },
    onError: (error) => toast.error('Rename failed', errorMessage(error)),
  })
  const remove = useMutation({
    mutationFn: (c: Conversation) => api.delete(`/api/agent/conversations/${c.id}`),
    onSuccess: (_, c) => {
      setDeleting(null)
      void client.invalidateQueries({ queryKey: ['agent', 'conversations'] })
      if (c.id === activeId) onNew()
    },
    onError: (error) => toast.error('Delete failed', errorMessage(error)),
  })
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="p-3">
        <Button variant="agent" className="w-full" icon={<MessageSquarePlus className="h-4 w-4" />} onClick={onNew}>
          New conversation
        </Button>
      </div>
      <div className="px-3 pb-1 text-xs font-medium text-fg-3">History</div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {list.isLoading ? (
          <LoadingBlock rows={5} />
        ) : list.error ? (
          <ErrorState error={list.error} compact onRetry={() => list.refetch()} />
        ) : (list.data ?? []).length === 0 ? (
          <div className="px-2 py-6 text-center text-sm text-fg-3">No conversations yet. Your requests and the agent&apos;s answers are kept here.</div>
        ) : (
          <ul className="space-y-0.5">
            {(list.data ?? []).map((c) => (
              <li key={c.id} className={cx('group relative rounded-md', c.id === activeId ? 'bg-violet-soft' : 'hover:bg-sunken')}>
                <button type="button" onClick={() => onPick(c.id)} className="block w-full px-2.5 py-2 pr-14 text-left" aria-current={c.id === activeId}>
                  <span className="line-clamp-2 text-sm text-fg">{c.title}</span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-fg-3">
                    {dateTime(c.updated_at)}
                    {c.last_status && c.last_status !== 'completed' ? <StatusBadge status={c.last_status} /> : null}
                  </span>
                </button>
                <span className="absolute right-1 top-1.5 flex opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
                  <button
                    type="button"
                    aria-label={`Rename ${c.title}`}
                    className="rounded p-1 text-fg-3 hover:bg-panel hover:text-fg"
                    onClick={() => {
                      setTitle(c.title)
                      setRenaming(c)
                    }}
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <button type="button" aria-label={`Delete ${c.title}`} className="rounded p-1 text-fg-3 hover:bg-panel hover:text-danger" onClick={() => setDeleting(c)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {renaming ? (
        <Dialog
          title="Rename conversation"
          onClose={() => setRenaming(null)}
          width={420}
          footer={
            <>
              <Button onClick={() => setRenaming(null)}>Cancel</Button>
              <Button variant="primary" loading={rename.isPending} disabled={!title.trim()} onClick={() => rename.mutate(renaming)}>
                Save name
              </Button>
            </>
          }
        >
          <Input aria-label="Conversation name" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} />
        </Dialog>
      ) : null}
      {deleting ? (
        <ConfirmDialog
          title="Delete conversation"
          body={
            <>
              &ldquo;{deleting.title}&rdquo; will be removed from your history. Audit entries of its runs remain in the audit log.
            </>
          }
          confirmLabel="Delete conversation"
          danger
          busy={remove.isPending}
          onConfirm={() => remove.mutate(deleting)}
          onClose={() => setDeleting(null)}
        />
      ) : null}
    </div>
  )
}

function Capabilities({ onClose, onPick }: { onClose: () => void; onPick: (text: string) => void }) {
  const query = useQuery({ queryKey: ['agent', 'tools'], queryFn: () => api.get<ToolCatalogue>('/api/agent/tools') })
  const [filter, setFilter] = useState('')
  const tools = ((query.data?.tools ?? []) as { name: string; module: string; title: string; description: string; risk: string; permission: string; examples: string[]; permitted: boolean }[]).filter(
    (t) => !filter || `${t.name} ${t.title} ${t.description}`.toLowerCase().includes(filter.toLowerCase()),
  )
  return (
    <Drawer title="What the agent can do" subtitle={query.data ? `${query.data.permitted} of ${query.data.total} tools are available to your role` : undefined} onClose={onClose} width={620}>
      <Input type="search" placeholder="Filter tools" aria-label="Filter tools" value={filter} onChange={(e) => setFilter(e.target.value)} />
      {query.isLoading ? <LoadingBlock /> : query.error ? <ErrorState error={query.error} /> : null}
      <ul className="space-y-2">
        {tools.map((tool) => (
          <li key={tool.name} className={cx('rounded-lg border border-line p-3', !tool.permitted && 'bg-sunken/60')}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold text-fg">{tool.title}</span>
              <code className="rounded bg-sunken px-1 py-px font-mono text-[11px] text-fg-2">{tool.name}</code>
              <RiskBadge risk={tool.risk} />
              {!tool.permitted ? <span className="text-xs text-fg-3">Not available to your role (needs {tool.permission})</span> : null}
            </div>
            <p className="mt-1 text-sm text-fg-2">{tool.description}</p>
            {tool.permitted && tool.examples.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {tool.examples.map((example) => (
                  <button key={example} type="button" onClick={() => onPick(example)} className="rounded-full border border-violet/30 px-2.5 py-0.5 text-xs text-violet-text hover:bg-violet-soft">
                    {example}
                  </button>
                ))}
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </Drawer>
  )
}

export default function AgentPage() {
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const { session, can } = useSession()
  const health = useHealth().data
  const activeId = conversationId ?? null
  const onConversation = useCallback((id: string) => navigate(`/agent/${id}`, { replace: true }), [navigate])
  const client = useQueryClient()
  const convo = useConversation(activeId, onConversation)
  // Opening a conversation refreshes its runs on the server (an approval may have been decided since):
  // keep the history list in step with what the thread now shows.
  const lastStatus = [...convo.messages].reverse().find((message) => message.run)?.run?.status ?? null
  useEffect(() => {
    if (lastStatus) void client.invalidateQueries({ queryKey: ['agent', 'conversations'] })
  }, [client, lastStatus, activeId])
  const [module, setModule] = useState<(typeof PROMPT_MODULES)[number]>('agent')
  const [historyOpen, setHistoryOpen] = useState(false)
  const [capabilities, setCapabilities] = useState(false)

  const modules = PROMPT_MODULES.filter((key) => {
    if (key === 'agent') return true
    const item = NAV.find((n) => n.module === key)
    return item ? item.permissions.length === 0 || can(...item.permissions) : false
  })

  const pick = (id: string) => {
    setHistoryOpen(false)
    navigate(`/agent/${id}`)
  }
  const startNew = () => {
    setHistoryOpen(false)
    navigate('/agent')
  }
  const firstName = session.user.name.split(' ')[0]

  const empty = (
    <div className="mx-auto max-w-[760px] py-4 sm:py-8">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet text-white">
          <Bot className="h-5 w-5" aria-hidden />
        </span>
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-fg">What do you need, {firstName}?</h2>
          <p className="text-sm text-fg-2">
            One agent for every module. It reads and acts with your permissions as {session.user.role_name}, shows its plan, and waits for your confirmation before it changes anything.
          </p>
        </div>
      </div>
      <LocalTabs
        className="mt-5"
        value={module}
        onChange={setModule}
        tabs={modules.map((key) => ({ value: key, label: key === 'agent' ? 'Suggested' : (NAV.find((n) => n.module === key)?.label ?? key).replace('Human Resources', 'HR').replace('Workflow Automation', 'Workflows') }))}
      />
      <div className="mt-3">
        <SuggestedPrompts module={module} onPick={(text) => void convo.send(text, { page: { module: 'agent' } })} disabled={convo.busy} />
      </div>
    </div>
  )

  if (!can('agent.use')) {
    return <EmptyState title="The agent is not available to your role" body="Your role does not hold the permission agent.use." />
  }

  return (
    <div className="flex h-full min-h-0">
      <aside className="hidden w-[272px] shrink-0 border-r border-line bg-panel lg:block">
        <HistoryList activeId={activeId} onPick={pick} onNew={startNew} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-panel px-3 py-2 sm:px-5">
          <div className="flex min-w-0 items-center gap-2">
            <IconButton label="Conversation history" className="lg:hidden" onClick={() => setHistoryOpen(true)}>
              <History className="h-4 w-4" />
            </IconButton>
            <h1 className="truncate text-lg font-semibold text-fg">Universal AI Agent</h1>
            <EngineChip engine={health?.engine} label={health?.engine_label} />
          </div>
          <div className="flex items-center gap-2">
            <Button icon={<Wrench className="h-3.5 w-3.5" />} onClick={() => setCapabilities(true)}>
              Capabilities
            </Button>
            <Button className="lg:hidden" variant="agent" icon={<MessageSquarePlus className="h-3.5 w-3.5" />} onClick={startNew}>
              New
            </Button>
          </div>
        </div>
        <Thread convo={convo} userName={session.user.name} page={{ module: 'agent' }} wide empty={empty} autoFocus />
      </div>
      {historyOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-nav/40" onClick={() => setHistoryOpen(false)} aria-hidden />
          <div className="absolute inset-y-0 left-0 flex w-[300px] max-w-[88vw] animate-slide-left flex-col bg-panel shadow-pop">
            <div className="flex items-center justify-between border-b border-line px-3 py-2">
              <span className="text-sm font-semibold">Conversations</span>
              <IconButton label="Close history" onClick={() => setHistoryOpen(false)}>
                <X className="h-4 w-4" />
              </IconButton>
            </div>
            <div className="min-h-0 flex-1">
              <HistoryList activeId={activeId} onPick={pick} onNew={startNew} />
            </div>
          </div>
        </div>
      ) : null}
      {capabilities ? (
        <Capabilities
          onClose={() => setCapabilities(false)}
          onPick={(text) => {
            setCapabilities(false)
            void convo.send(text, { page: { module: 'agent' } })
          }}
        />
      ) : null}
    </div>
  )
}
