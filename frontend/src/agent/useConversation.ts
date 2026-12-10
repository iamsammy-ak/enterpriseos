import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { ApiError, api, errorMessage } from '../api/client'
import { postStream, type StreamEvent } from '../api/sse'
import type { AgentMessage, Attachment, Conversation, PageContext, RunResult } from '../api/types'
import { initialRun, reduceRun, type LiveRun } from './runState'

export interface SendOptions {
  attachments?: Attachment[]
  answer?: { run_id: string; field: string; value: unknown; label: string }
  page?: PageContext | null
}

export interface PendingTurn {
  text: string
  attachments: Attachment[]
  live: LiveRun
}

/** After the agent did (or may have done) something, every open page must show the new state. */
export function invalidateAfterAgent(client: QueryClient) {
  void client.invalidateQueries({
    predicate: (query) => {
      const head = query.queryKey[0]
      return head !== 'agent-conversation' && head !== 'me' && head !== 'meta'
    },
  })
}

const PACE_MS = import.meta.env.MODE === 'test' ? 0 : 45

export interface ConversationApi {
  conversationId: string | null
  messages: AgentMessage[]
  loading: boolean
  loadError: unknown
  pending: PendingTurn | null
  busy: boolean
  error: string | null
  actionBusy: string | null
  send: (text: string, options?: SendOptions) => Promise<void>
  confirm: (runId: string, token: string) => Promise<void>
  cancel: (runId: string) => Promise<void>
  stop: () => void
  clearError: () => void
}

/**
 * One agent conversation: stored messages from the API plus the turn that is streaming right now.
 * `onConversation` fires when the backend creates the conversation for the first message.
 */
export function useConversation(conversationId: string | null, onConversation?: (id: string) => void): ConversationApi {
  const client = useQueryClient()
  const [pending, setPending] = useState<PendingTurn | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const idRef = useRef(conversationId)
  idRef.current = conversationId

  const query = useQuery({
    queryKey: ['agent-conversation', conversationId],
    queryFn: () => api.get<Conversation>(`/api/agent/conversations/${conversationId}`),
    enabled: Boolean(conversationId),
    staleTime: 5_000,
  })

  useEffect(() => () => abortRef.current?.abort(), [])

  const send = useCallback(
    async (text: string, options: SendOptions = {}) => {
      const trimmed = text.trim()
      if (!trimmed && !(options.attachments && options.attachments.length)) return
      setError(null)
      const controller = new AbortController()
      abortRef.current?.abort()
      abortRef.current = controller
      let live = initialRun()
      setPending({ text: trimmed, attachments: options.attachments ?? [], live })

      const queue: StreamEvent[] = []
      let draining = false
      let finished: (() => void) | null = null
      const apply = (event: StreamEvent) => {
        live = reduceRun(live, event)
        if (event.event === 'run' && live.conversationId && live.conversationId !== idRef.current) {
          idRef.current = live.conversationId
        }
        setPending((current) => (current ? { ...current, live } : current))
      }
      const drain = () => {
        if (PACE_MS === 0) {
          while (queue.length) apply(queue.shift() as StreamEvent)
          draining = false
          finished?.()
          return
        }
        const next = queue.shift()
        if (!next) {
          draining = false
          finished?.()
          return
        }
        apply(next)
        // Stage changes are paced so the timeline can be followed; everything else is applied at once.
        window.setTimeout(drain, next.event === 'stage' ? PACE_MS : 0)
      }
      const onEvent = (event: StreamEvent) => {
        queue.push(event)
        if (!draining) {
          draining = true
          drain()
        }
      }

      try {
        await postStream(
          '/api/agent/ask',
          {
            text: trimmed,
            conversation_id: idRef.current ?? undefined,
            page: options.page ?? undefined,
            attachment_ids: (options.attachments ?? []).map((a) => a.id),
            answer: options.answer,
          },
          onEvent,
          controller.signal,
        )
        if (draining) await new Promise<void>((resolve) => (finished = resolve))
        if (live.error) setError(live.error.message)
        const id = live.conversationId
        if (id) {
          // Show the stored turn at once, then let the refetch confirm it.
          if (live.message) {
            const userMessage: AgentMessage = {
              id: live.userMessageId ?? `local-${Date.now()}`,
              conversation_id: id,
              role: 'user',
              text: trimmed,
              blocks: [],
              attachments: (options.attachments ?? []).map((a) => ({ id: a.id, filename: a.filename, kind: a.kind })),
              meta: {},
              created_at: live.message.created_at,
            }
            client.setQueryData<Conversation>(['agent-conversation', id], (old) => {
              const base: Conversation = old ?? { id, title: trimmed.slice(0, 80), created_at: live.message!.created_at, updated_at: live.message!.created_at, message_count: 0, messages: [] }
              const existing = base.messages ?? []
              if (existing.some((m) => m.id === live.message!.id)) return base
              return { ...base, messages: [...existing, userMessage, live.message!] }
            })
          }
          if (id !== conversationId) onConversation?.(id)
          void client.invalidateQueries({ queryKey: ['agent-conversation', id] })
        }
      } catch (err) {
        if (!(err instanceof DOMException && err.name === 'AbortError')) {
          setError(err instanceof ApiError && err.isNoAccess ? `${err.message}${err.permission ? ` (missing permission: ${err.permission})` : ''}` : errorMessage(err))
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null
        setPending(null)
        invalidateAfterAgent(client)
      }
    },
    [client, conversationId, onConversation],
  )

  const act = useCallback(
    async (kind: 'confirm' | 'cancel', runId: string, token?: string) => {
      setError(null)
      setActionBusy(`${kind}:${runId}`)
      try {
        const result = await api.post<RunResult>(`/api/agent/runs/${runId}/${kind}`, kind === 'confirm' ? { token } : {})
        const id = result.run.conversation_id
        client.setQueryData<Conversation>(['agent-conversation', id], (old) => {
          if (!old) return old
          const messages = (old.messages ?? []).map((m) => (m.run_id === runId ? { ...m, run: result.run } : m))
          if (!messages.some((m) => m.id === result.message.id)) messages.push({ ...result.message, run: result.message.run ?? result.run })
          return { ...old, messages }
        })
        await client.invalidateQueries({ queryKey: ['agent-conversation', id] })
      } catch (err) {
        // 409: wrong, foreign or expired token. Nothing ran; refresh so the card shows its real state.
        setError(errorMessage(err))
        if (idRef.current) await client.invalidateQueries({ queryKey: ['agent-conversation', idRef.current] })
      } finally {
        setActionBusy(null)
        invalidateAfterAgent(client)
      }
    },
    [client],
  )

  const confirm = useCallback((runId: string, token: string) => act('confirm', runId, token), [act])
  const cancel = useCallback((runId: string) => act('cancel', runId), [act])
  const stop = useCallback(() => abortRef.current?.abort(), [])
  const clearError = useCallback(() => setError(null), [])

  return {
    conversationId,
    messages: conversationId ? (query.data?.messages ?? []) : [],
    loading: Boolean(conversationId) && query.isLoading,
    loadError: query.error,
    pending,
    busy: pending !== null,
    error,
    actionBusy,
    send,
    confirm,
    cancel,
    stop,
    clearError,
  }
}
