import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Bot, Maximize2, MessageSquarePlus, Sparkles, X } from 'lucide-react'
import { label as toLabel } from '../lib/format'
import { navLabel } from '../lib/nav'
import { useDock } from '../state/dock'
import { useHealth, useSession } from '../state/session'
import { Button, IconButton, cx } from '../components/ui'
import { Popover } from '../components/overlays'
import { SuggestedPrompts, Thread } from './Conversation'
import { EngineChip } from './RunTrace'
import { useConversation } from './useConversation'

/** The agent as a right-side panel on every page. It sends the current module and open record as context. */
export function AgentDock() {
  const dock = useDock()
  const { session } = useSession()
  const health = useHealth().data
  const location = useLocation()
  const [conversationId, setConversationId] = useState<string | null>(null)
  const onConversation = useCallback((id: string) => setConversationId(id), [])
  const convo = useConversation(conversationId, onConversation)
  const module = dock.page.module ?? 'dashboard'

  // A prompt handed over by an "Ask the agent" entry point is sent once the dock is open.
  const { promptSeq, takePrompt, open } = dock
  const send = convo.send
  const page = dock.page
  useEffect(() => {
    if (!open) return
    const prompt = takePrompt()
    if (prompt) void send(prompt, { page })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [promptSeq, open])

  // The full workspace replaces the dock.
  const onAgentPage = location.pathname.startsWith('/agent')
  useEffect(() => {
    if (onAgentPage && dock.open) dock.setOpen(false)
  }, [onAgentPage, dock])

  // Record drawers make room for the dock instead of covering it (see --dock-offset in index.css).
  const visible = dock.open && !onAgentPage
  useEffect(() => {
    if (visible) document.documentElement.dataset.dock = 'open'
    else delete document.documentElement.dataset.dock
    return () => {
      delete document.documentElement.dataset.dock
    }
  }, [visible])

  if (!visible) return null

  const closeOnSmall = () => {
    if (window.innerWidth < 1024) dock.setOpen(false)
  }

  const contextLabel = (
    <span className="flex flex-wrap items-center gap-1.5" data-testid="dock-context">
      <Sparkles className="h-3 w-3 text-violet" aria-hidden />
      Context: <span className="font-medium text-fg">{navLabel(module)}</span>
      {dock.record ? (
        <>
          <span className="text-fg-3">/</span>
          <span className="font-medium text-fg">
            {toLabel(dock.record.record_type)} {dock.record.label}
          </span>
        </>
      ) : null}
    </span>
  )

  const empty = (
    <div className="py-2">
      <div className="flex items-start gap-2.5">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-violet text-white">
          <Bot className="h-4 w-4" aria-hidden />
        </span>
        <div>
          <div className="text-sm font-semibold text-fg">Ask about {dock.record ? `${toLabel(dock.record.record_type).toLowerCase()} ${dock.record.label}` : navLabel(module)}</div>
          <p className="text-xs text-fg-2">The agent knows which page you are on{dock.record ? ' and which record is open' : ''}. It acts as you, {session.user.role_name}.</p>
        </div>
      </div>
      <div className="mt-3 text-xs font-medium text-fg-3">Suggested for {navLabel(module)}</div>
      <div className="mt-1.5">
        <SuggestedPrompts module={module} layout="list" onPick={(text) => void convo.send(text, { page: dock.page })} disabled={convo.busy} />
      </div>
    </div>
  )

  return (
    <>
      <div className="fixed inset-0 z-[44] bg-nav/30 lg:hidden" onClick={() => dock.setOpen(false)} aria-hidden />
      <aside
        aria-label="Agent dock"
        data-testid="agent-dock"
        className={cx('fixed inset-y-0 right-0 z-[45] flex w-full max-w-[460px] animate-slide-in flex-col border-l border-line bg-bg shadow-drawer', 'lg:relative lg:w-[440px] lg:max-w-none lg:shrink-0 lg:animate-none lg:shadow-none')}
      >
        <div className="flex items-center justify-between gap-2 border-b border-line bg-panel px-3 py-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-violet text-white">
              <Bot className="h-3.5 w-3.5" aria-hidden />
            </span>
            <span className="truncate text-sm font-semibold text-fg">Agent</span>
            <EngineChip engine={health?.engine} label={health?.engine_label} compact />
          </div>
          <div className="flex items-center">
            <IconButton label="New conversation" onClick={() => setConversationId(null)} disabled={convo.busy}>
              <MessageSquarePlus className="h-4 w-4" />
            </IconButton>
            <Link
              to={conversationId ? `/agent/${conversationId}` : '/agent'}
              aria-label="Open in the full workspace"
              title="Open in the full workspace"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-2 hover:bg-sunken hover:text-fg"
            >
              <Maximize2 className="h-4 w-4" />
            </Link>
            <IconButton label="Close agent dock" onClick={() => dock.setOpen(false)}>
              <X className="h-4 w-4" />
            </IconButton>
          </div>
        </div>
        <Thread convo={convo} userName={session.user.name} page={dock.page} empty={empty} onNavigate={closeOnSmall} composerContext={contextLabel} autoFocus />
      </aside>
    </>
  )
}

/** "Ask the agent" on a module page: prompts that fit the module and the role, sent to the dock. */
export function AskAgent({ module, label = 'Ask the agent', variant = 'secondary' }: { module?: string; label?: string; variant?: 'secondary' | 'agent' }) {
  const dock = useDock()
  const target = module ?? dock.page.module ?? 'dashboard'
  return (
    <Popover
      width={340}
      trigger={({ toggle }) => (
        <Button variant={variant} icon={<Sparkles className={cx('h-3.5 w-3.5', variant === 'secondary' && 'text-violet')} />} onClick={toggle} data-testid="ask-agent">
          {label}
        </Button>
      )}
    >
      {(close) => (
        <div className="p-2.5">
          <div className="mb-1.5 px-0.5 text-xs font-medium text-fg-3">Ask about {navLabel(target)}</div>
          <SuggestedPrompts
            module={target}
            layout="list"
            limit={5}
            onPick={(text) => {
              close()
              dock.ask(text)
            }}
          />
          <button
            type="button"
            className="mt-2 w-full rounded-md border border-dashed border-line-strong px-3 py-1.5 text-sm text-fg-2 hover:bg-sunken"
            onClick={() => {
              close()
              dock.ask()
            }}
          >
            Ask something else
          </button>
        </div>
      )}
    </Popover>
  )
}

/** For a record drawer: opens the dock with that record as context. */
export function AskAboutRecord({ label = 'Ask the agent about this' }: { label?: string }) {
  const dock = useDock()
  return (
    <Button icon={<Sparkles className="h-3.5 w-3.5 text-violet" />} onClick={() => dock.ask()} data-testid="ask-about-record">
      {label}
    </Button>
  )
}
