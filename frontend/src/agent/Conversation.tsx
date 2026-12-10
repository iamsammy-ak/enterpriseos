import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowUp, Bot, FileSpreadsheet, FileText, Paperclip, Square, X } from 'lucide-react'
import { api, errorMessage } from '../api/client'
import type { AgentMessage, AgentRun, ApprovalStatusBlock, Attachment, PageContext, ResultBlock, Suggestions } from '../api/types'
import { dateTime, fileSize, label as toLabel } from '../lib/format'
import { navLabel } from '../lib/nav'
import { Avatar, Spinner, cx } from '../components/ui'
import { ErrorState } from '../components/states'
import { BlockView, RiskBadge, type BlockContext } from './blocks'
import { EngineChip, RunTrace, type TraceData } from './RunTrace'
import type { PlanStep } from './runState'
import type { ConversationApi, PendingTurn, SendOptions } from './useConversation'

/* ---------- messages ---------- */

function UserBubble({ text, attachments, name }: { text: string; attachments?: { filename?: string; kind?: string }[]; name: string }) {
  return (
    <div className="flex justify-end gap-2.5">
      <div className="min-w-0 max-w-[85%]">
        <div className="whitespace-pre-wrap break-words rounded-xl rounded-tr-sm bg-accent px-3.5 py-2 text-sm text-white shadow-card">{text || 'Attached file'}</div>
        {attachments && attachments.length > 0 ? (
          <div className="mt-1 flex flex-wrap justify-end gap-1">
            {attachments.map((a, i) => (
              <span key={i} className="inline-flex items-center gap-1 rounded border border-line bg-panel px-1.5 py-0.5 text-xs text-fg-2">
                {a.kind === 'table' ? <FileSpreadsheet className="h-3 w-3" aria-hidden /> : <FileText className="h-3 w-3" aria-hidden />}
                {a.filename}
              </span>
            ))}
          </div>
        ) : null}
      </div>
      <Avatar name={name} size={28} className="mt-0.5" />
    </div>
  )
}

function AgentAvatar() {
  return (
    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-violet text-white" aria-hidden>
      <Bot className="h-4 w-4" />
    </span>
  )
}

function traceOfRun(run: AgentRun): TraceData {
  return {
    status: run.status,
    outcome: run.outcome,
    engine: run.engine,
    engineLabel: run.engine_label,
    model: run.model,
    intent: run.intent,
    confidence: run.confidence,
    stages: run.stages,
    plan: (run.plan ?? []) as unknown as PlanStep[],
    tools: run.tools,
    dataAccessed: run.data_accessed,
  }
}

function blockIndexInRun(run: AgentRun | null | undefined, block: ResultBlock): number | undefined {
  if (!run) return undefined
  const text = JSON.stringify(block)
  const index = (run.blocks ?? []).findIndex((b) => JSON.stringify(b) === text)
  return index === -1 ? undefined : index
}

interface AssistantProps {
  message: AgentMessage
  firstOfRun: boolean
  latest: boolean
  wide?: boolean
  convo: ConversationApi
  onSend: (text: string, options?: SendOptions) => void
  onNavigate?: () => void
}

function AssistantMessage({ message, firstOfRun, latest, wide, convo, onSend, onNavigate }: AssistantProps) {
  const run = message.run ?? null
  const blocks = (message.blocks ?? []) as unknown as ResultBlock[]
  const context = (block: ResultBlock): BlockContext => ({
    runId: run?.id ?? message.run_id,
    blockIndex: block.type === 'table' ? blockIndexInRun(run, block) : undefined,
    runStatus: run?.status ?? null,
    confirmationExpired: Boolean(run?.confirmation?.expired),
    liveApproval: (run?.approval as ApprovalStatusBlock | null | undefined) ?? null,
    busy: convo.actionBusy,
    onConfirm: convo.confirm,
    onCancel: convo.cancel,
    onAnswer: (text, answer) => onSend(text, { answer }),
    onNavigate,
    interactive: latest,
  })
  const suggestions = latest && run ? (run.suggestions ?? []) : []
  return (
    <div className="flex gap-2.5" data-testid="assistant-message" data-run-status={run?.status ?? ''}>
      <AgentAvatar />
      <div className="min-w-0 flex-1 space-y-2.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-semibold text-fg">EnterpriseOS Agent</span>
          <EngineChip engine={run?.engine ?? (message.meta?.engine as string)} label={run?.engine_label ?? (message.meta?.engine_label as string)} model={run?.model ?? (message.meta?.model as string)} compact />
          <span className="text-xs text-fg-3">{dateTime(message.created_at)}</span>
        </div>
        {firstOfRun && run ? <RunTrace trace={traceOfRun(run)} defaultOpen={latest && (run.status === 'awaiting_confirmation' || run.status === 'failed')} onNavigate={onNavigate} wide={wide} /> : null}
        {message.text ? <p className="max-w-[80ch] whitespace-pre-wrap break-words text-sm leading-relaxed text-fg">{message.text}</p> : null}
        {blocks.map((block, i) => (
          <BlockView key={i} block={block} context={context(block)} />
        ))}
        {run && (run.notes ?? []).length > 0 ? (
          <ul className="space-y-0.5 text-xs text-fg-3">
            {(run.notes ?? []).map((note, i) => (
              <li key={i}>{note}</li>
            ))}
          </ul>
        ) : null}
        {suggestions.length > 0 ? (
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {suggestions.map((s) => (
              <button key={s} type="button" disabled={convo.busy} onClick={() => onSend(s)} className="rounded-full border border-violet/30 bg-panel px-2.5 py-1 text-xs text-violet-text transition-colors hover:bg-violet-soft disabled:opacity-50">
                {s}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  )
}

function LiveMessage({ pending, wide }: { pending: PendingTurn; wide?: boolean }) {
  const live = pending.live
  const trace: TraceData = {
    status: live.status,
    outcome: live.outcome,
    engine: live.engine,
    model: live.model,
    stages: live.stages,
    plan: live.plan?.steps ?? [],
    tools: live.tools,
    live: !live.done,
  }
  return (
    <div className="flex gap-2.5" data-testid="live-message" aria-live="polite">
      <AgentAvatar />
      <div className="min-w-0 flex-1 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-fg">EnterpriseOS Agent</span>
          {live.engine ? <EngineChip engine={live.engine} model={live.model} compact /> : null}
          <span className="flex items-center gap-1 text-xs text-violet-text">
            <Spinner className="h-3 w-3 text-violet" />
            Working
          </span>
        </div>
        <RunTrace trace={trace} defaultOpen wide={wide} />
        {live.blocks.filter(Boolean).map((block, i) => (
          <BlockView key={i} block={block} context={{ runId: live.runId, runStatus: 'streaming', interactive: false }} />
        ))}
      </div>
    </div>
  )
}

/* ---------- suggested prompts ---------- */

export function useSuggestions(module: string) {
  return useQuery({
    queryKey: ['agent', 'suggestions', module],
    queryFn: () => api.get<Suggestions>('/api/agent/suggestions', { module }),
    staleTime: 60_000,
  })
}

export function SuggestedPrompts({ module, onPick, disabled, limit, layout = 'grid' }: { module: string; onPick: (text: string) => void; disabled?: boolean; limit?: number; layout?: 'grid' | 'list' }) {
  const query = useSuggestions(module)
  const items = ((query.data?.suggestions ?? []) as { text: string; tool?: string; title?: string; risk?: string }[]).slice(0, limit ?? 12)
  if (query.isLoading) return <div className="flex justify-center py-4"><Spinner /></div>
  if (query.error) return <ErrorState error={query.error} compact onRetry={() => query.refetch()} />
  if (items.length === 0) return <div className="py-3 text-center text-sm text-fg-3">No suggested prompts for your role in {navLabel(module)}.</div>
  return (
    <ul className={cx(layout === 'grid' ? 'grid gap-2 sm:grid-cols-2' : 'space-y-1.5')} data-testid="suggested-prompts">
      {items.map((item) => (
        <li key={item.text}>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPick(item.text)}
            className="group flex h-full w-full flex-col items-start gap-1 rounded-lg border border-line bg-panel px-3 py-2 text-left transition-colors hover:border-violet/50 hover:bg-violet-soft/40 disabled:opacity-50"
          >
            <span className="text-sm text-fg">{item.text}</span>
            <span className="flex flex-wrap items-center gap-1.5 text-xs text-fg-3">
              {item.title}
              {item.risk ? <RiskBadge risk={item.risk} /> : null}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

/* ---------- composer ---------- */

const ACCEPT = '.csv,.xlsx,.txt,.md,.pdf,.docx,.json'

export function Composer({ onSend, busy, onStop, placeholder, contextLabel, autoFocus }: { onSend: (text: string, attachments: Attachment[]) => void; busy: boolean; onStop?: () => void; placeholder?: string; contextLabel?: ReactNode; autoFocus?: boolean }) {
  const [text, setText] = useState('')
  const [attachments, setAttachments] = useState<Attachment[]>([])
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const areaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (autoFocus) areaRef.current?.focus()
  }, [autoFocus])

  const submit = () => {
    if (busy || uploading) return
    if (!text.trim() && attachments.length === 0) return
    onSend(text.trim() || (attachments[0]?.kind === 'table' ? 'Import the attached file' : 'Process the attached document'), attachments)
    setText('')
    setAttachments([])
    setUploadError(null)
  }
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }
  const upload = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setUploading(true)
    setUploadError(null)
    try {
      for (const file of Array.from(files)) {
        const form = new FormData()
        form.append('file', file)
        const attachment = await api.upload<Attachment>('/api/agent/attachments', form)
        setAttachments((list) => [...list, attachment])
      }
    } catch (error) {
      setUploadError(errorMessage(error))
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  return (
    <div className="rounded-xl border border-line-strong bg-panel shadow-card transition-colors focus-within:border-violet focus-within:ring-2 focus-within:ring-violet/15">
      {contextLabel ? <div className="border-b border-line px-3 py-1.5 text-xs text-fg-2">{contextLabel}</div> : null}
      {attachments.length > 0 || uploadError ? (
        <div className="flex flex-wrap gap-1.5 border-b border-line px-3 py-2">
          {attachments.map((a) => (
            <span key={a.id} className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-line bg-bg px-2 py-1 text-xs text-fg">
              {a.kind === 'table' ? <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-ok" aria-hidden /> : <FileText className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden />}
              <span className="truncate">{a.filename}</span>
              <span className="shrink-0 text-fg-3">
                {fileSize(a.size)}
                {a.kind === 'table' && a.detected?.record_type ? `, looks like ${toLabel(String(a.detected.record_type)).toLowerCase()}` : a.kind === 'document' ? ', stored in Documents' : ''}
              </span>
              <button type="button" aria-label={`Remove ${a.filename}`} className="rounded text-fg-3 hover:text-fg" onClick={() => setAttachments((list) => list.filter((x) => x.id !== a.id))}>
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
          {uploadError ? (
            <span className="inline-flex items-center gap-1 text-xs text-danger" role="alert">
              <AlertTriangle className="h-3 w-3" aria-hidden />
              {uploadError}
            </span>
          ) : null}
        </div>
      ) : null}
      <div className="flex items-end gap-1.5 p-1.5">
        <input ref={fileRef} type="file" accept={ACCEPT} multiple className="hidden" onChange={(e) => void upload(e.target.files)} data-testid="attach-input" />
        <button type="button" aria-label="Attach a file" title="Attach a file (CSV, XLSX, TXT, MD, PDF, DOCX, JSON)" disabled={busy || uploading} onClick={() => fileRef.current?.click()} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-fg-2 hover:bg-sunken hover:text-fg disabled:opacity-40">
          {uploading ? <Spinner /> : <Paperclip className="h-4 w-4" />}
        </button>
        <textarea
          ref={areaRef}
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            e.target.style.height = 'auto'
            e.target.style.height = `${Math.min(160, e.target.scrollHeight)}px`
          }}
          onKeyDown={onKey}
          placeholder={placeholder ?? 'Ask about your company or tell the agent what to do'}
          aria-label="Message to the agent"
          className="max-h-40 min-h-[36px] min-w-0 flex-1 resize-none bg-transparent px-1.5 py-2 text-sm text-fg placeholder:overflow-hidden placeholder:text-ellipsis placeholder:whitespace-nowrap placeholder:text-fg-3 focus:outline-none"
        />
        {busy && onStop ? (
          <button type="button" aria-label="Stop" title="Stop waiting for the answer" onClick={onStop} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sunken text-fg hover:bg-line">
            <Square className="h-3.5 w-3.5" />
          </button>
        ) : (
          <button type="button" aria-label="Send" disabled={busy || uploading || (!text.trim() && attachments.length === 0)} onClick={submit} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-violet text-white transition-colors hover:bg-violet-text disabled:bg-sunken disabled:text-fg-3">
            <ArrowUp className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  )
}

/* ---------- thread ---------- */

export interface ThreadProps {
  convo: ConversationApi
  userName: string
  page?: PageContext | null
  wide?: boolean
  empty: ReactNode
  onNavigate?: () => void
  composerContext?: ReactNode
  autoFocus?: boolean
}

/** The message list and composer, shared by the full workspace and the dock. */
export function Thread({ convo, userName, page, wide, empty, onNavigate, composerContext, autoFocus }: ThreadProps) {
  const endRef = useRef<HTMLDivElement>(null)
  const send = (text: string, options: SendOptions = {}) => void convo.send(text, { page, ...options })

  const messages = convo.messages
  const firstOfRun = useMemo(() => {
    const seen = new Set<string>()
    const first = new Set<string>()
    for (const m of messages) {
      if (m.role !== 'assistant' || !m.run_id) continue
      if (!seen.has(m.run_id)) {
        seen.add(m.run_id)
        first.add(m.id)
      }
    }
    return first
  }, [messages])
  const lastAssistantId = [...messages].reverse().find((m) => m.role === 'assistant')?.id
  const lastRunId = [...messages].reverse().find((m) => m.role === 'assistant')?.run_id

  const count = messages.length
  const liveKey = convo.pending ? `${convo.pending.live.stages.length}-${convo.pending.live.blocks.length}-${convo.pending.live.tools.length}` : ''
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [count, liveKey])

  const isEmpty = messages.length === 0 && !convo.pending && !convo.loading

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className={cx('mx-auto w-full space-y-5 px-3 py-4 sm:px-5', wide ? 'max-w-[980px]' : '')}>
          {convo.loading ? (
            <div className="flex justify-center py-10">
              <Spinner />
            </div>
          ) : convo.loadError ? (
            <ErrorState error={convo.loadError} />
          ) : isEmpty ? (
            empty
          ) : null}
          {messages.map((message) =>
            message.role === 'user' ? (
              <UserBubble key={message.id} text={message.text} attachments={message.attachments as { filename?: string; kind?: string }[]} name={userName} />
            ) : (
              <AssistantMessage
                key={message.id}
                message={message}
                firstOfRun={firstOfRun.has(message.id)}
                latest={!convo.pending && (message.id === lastAssistantId || (Boolean(message.run_id) && message.run_id === lastRunId))}
                wide={wide}
                convo={convo}
                onSend={send}
                onNavigate={onNavigate}
              />
            ),
          )}
          {convo.pending ? (
            <>
              <UserBubble text={convo.pending.text} attachments={convo.pending.attachments} name={userName} />
              <LiveMessage pending={convo.pending} wide={wide} />
            </>
          ) : null}
          <div ref={endRef} />
        </div>
      </div>
      <div className={cx('mx-auto w-full shrink-0 px-3 pb-3 pt-1 sm:px-5', wide ? 'max-w-[980px]' : '')}>
        {convo.error ? (
          <div className="mb-2 flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-fg" role="alert">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden />
            <span className="min-w-0 flex-1">{convo.error}</span>
            <button type="button" aria-label="Dismiss" className="text-fg-3 hover:text-fg" onClick={convo.clearError}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : null}
        <Composer onSend={(text, attachments) => send(text, { attachments })} busy={convo.busy} onStop={convo.stop} contextLabel={composerContext} autoFocus={autoFocus} />
        <p className="mt-1.5 text-center text-2xs text-fg-3">The agent acts with your permissions. Actions that change records wait for your confirmation, and approvals cannot be skipped.</p>
      </div>
    </div>
  )
}
