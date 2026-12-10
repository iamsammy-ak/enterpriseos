import type { StreamEvent } from '../api/sse'
import type { AgentMessage, AgentStage, ResultBlock, ToolCall } from '../api/types'

/** The nine recorded stages of every agent run, in order. */
export const STAGES: { index: number; key: string; name: string }[] = [
  { index: 1, key: 'intent', name: 'Intent recognition' },
  { index: 2, key: 'context', name: 'Context retrieval' },
  { index: 3, key: 'permission', name: 'Permission validation' },
  { index: 4, key: 'plan', name: 'Action planning' },
  { index: 5, key: 'tools', name: 'Tool selection' },
  { index: 6, key: 'execution', name: 'Execution' },
  { index: 7, key: 'verification', name: 'Result verification' },
  { index: 8, key: 'audit', name: 'Audit logging' },
  { index: 9, key: 'response', name: 'Natural-language response' },
]

export type StageStatus = 'pending' | 'running' | 'ok' | 'skipped' | 'failed' | 'blocked' | 'waiting'

export interface PlanStep {
  n: number
  text: string
  tool?: string | null
}

export interface PlanTool {
  name: string
  title: string
  module: string
  risk: string
}

export interface LiveConfirmation {
  run_id: string
  tool?: string
  risk?: string
  summary?: string
  token: string
  expires_at: string
}

export interface LiveRun {
  runId: string | null
  conversationId: string | null
  userMessageId: string | null
  engine: string | null
  model: string | null
  stages: AgentStage[]
  plan: { steps: PlanStep[]; tools: PlanTool[] } | null
  tools: ToolCall[]
  blocks: ResultBlock[]
  confirmation: LiveConfirmation | null
  message: AgentMessage | null
  /** Set by the `done` event; until then the run is still streaming. */
  status: string | null
  outcome: string | null
  error: { code: string; message: string } | null
  done: boolean
}

export function initialRun(): LiveRun {
  return {
    runId: null,
    conversationId: null,
    userMessageId: null,
    engine: null,
    model: null,
    stages: [],
    plan: null,
    tools: [],
    blocks: [],
    confirmation: null,
    message: null,
    status: null,
    outcome: null,
    error: null,
    done: false,
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {}
}

/** Applies one server-sent event to the run. Unknown events are ignored so a newer backend cannot break the page. */
export function reduceRun(state: LiveRun, event: StreamEvent): LiveRun {
  const data = asRecord(event.data)
  switch (event.event) {
    case 'run':
      return {
        ...state,
        runId: (data.run_id as string) ?? state.runId,
        conversationId: (data.conversation_id as string) ?? state.conversationId,
        userMessageId: (data.user_message_id as string) ?? state.userMessageId,
        engine: (data.engine as string) ?? state.engine,
        model: (data.model as string | null) ?? null,
      }
    case 'stage': {
      const stage = data as unknown as AgentStage
      if (typeof stage.index !== 'number') return state
      const rest = state.stages.filter((s) => s.index !== stage.index)
      return { ...state, stages: [...rest, stage].sort((a, b) => a.index - b.index) }
    }
    case 'plan':
      return { ...state, plan: { steps: (data.steps as PlanStep[]) ?? [], tools: (data.tools as PlanTool[]) ?? [] } }
    case 'tool': {
      const tool = data as unknown as ToolCall
      if (!tool.name) return state
      // A tool reports several times (planned, started, executed): keep one row per call, latest state wins.
      let index = -1
      for (let i = state.tools.length - 1; i >= 0; i--) {
        if (state.tools[i].name === tool.name && !isTerminalTool(state.tools[i].status)) {
          index = i
          break
        }
      }
      if (index === -1) return { ...state, tools: [...state.tools, tool] }
      const tools = state.tools.slice()
      tools[index] = tool
      return { ...state, tools }
    }
    case 'block': {
      const index = typeof data.index === 'number' ? data.index : state.blocks.length
      const block = data.block as ResultBlock | undefined
      if (!block) return state
      const blocks = state.blocks.slice()
      blocks[index] = block
      return { ...state, blocks }
    }
    case 'confirmation':
      return { ...state, confirmation: data as unknown as LiveConfirmation }
    case 'message': {
      const message = data as unknown as AgentMessage
      return { ...state, message, conversationId: message.conversation_id ?? state.conversationId }
    }
    case 'done':
      return { ...state, done: true, status: (data.status as string) ?? state.status, outcome: (data.outcome as string) ?? state.outcome }
    case 'error':
      return {
        ...state,
        done: true,
        status: 'failed',
        error: { code: (data.code as string) ?? 'stream_error', message: (data.message as string) ?? 'The stream failed.' },
      }
    default:
      return state
  }
}

function isTerminalTool(status: string): boolean {
  return status === 'executed' || status === 'previewed' || status === 'denied' || status === 'failed'
}

export interface StageSlot {
  index: number
  key: string
  name: string
  status: StageStatus
  detail: string
  duration_ms: number
}

/** Always nine slots: stages that have not reported yet are `pending`. */
export function stageSlots(stages: AgentStage[] | undefined | null): StageSlot[] {
  return STAGES.map((def) => {
    const found = (stages ?? []).find((s) => s.index === def.index || s.key === def.key)
    return {
      index: def.index,
      key: def.key,
      name: found?.name ?? def.name,
      status: (found?.status as StageStatus) ?? 'pending',
      detail: found?.detail ?? '',
      duration_ms: found?.duration_ms ?? 0,
    }
  })
}

export interface StatusInfo {
  label: string
  tone: 'ok' | 'warn' | 'danger' | 'info' | 'neutral' | 'violet'
  explanation: string
}

/** What a run status means, in the words shown to the user. Nothing here claims more than the backend reported. */
export function describeStatus(status: string | null | undefined, outcome?: string | null): StatusInfo {
  switch (status) {
    case 'completed':
      if (outcome === 'not_understood') return { label: 'Not understood', tone: 'warn', explanation: 'The request was not mapped to a capability. Nothing was read or changed.' }
      if (outcome === 'not_connected') return { label: 'Not connected', tone: 'warn', explanation: 'The system this needs is not connected. Nothing was read or changed.' }
      if (outcome === 'drafted') return { label: 'Drafted', tone: 'ok', explanation: 'A draft was created and verified. Nothing was submitted.' }
      if (outcome === 'auto_approved') return { label: 'Executed', tone: 'ok', explanation: 'Executed and approved automatically under the policy.' }
      if (outcome === 'simulated') return { label: 'Simulated', tone: 'warn', explanation: 'Ran against a demo simulator, not a real system.' }
      return { label: 'Completed', tone: 'ok', explanation: 'Executed and verified against the records.' }
    case 'needs_input':
      return { label: 'Needs your input', tone: 'info', explanation: 'The agent needs one more detail before it can continue.' }
    case 'awaiting_confirmation':
      return { label: 'Awaiting your confirmation', tone: 'warn', explanation: 'Nothing has been executed. Review the preview, then confirm or cancel.' }
    case 'awaiting_approval':
      return { label: 'Awaiting approval', tone: 'warn', explanation: 'Submitted. It takes effect only after the approvers named in the policy decide.' }
    case 'denied':
      return { label: 'Denied', tone: 'danger', explanation: 'Your role does not hold the permission this needs. Nothing was read or changed.' }
    case 'failed':
      return { label: 'Failed', tone: 'danger', explanation: 'The run failed. Nothing is reported as done.' }
    case 'cancelled':
      return { label: 'Cancelled', tone: 'neutral', explanation: 'Cancelled. Nothing was executed.' }
    default:
      return { label: 'Working', tone: 'violet', explanation: 'The agent is working through its stages.' }
  }
}
