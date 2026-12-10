import { describe, expect, it } from 'vitest'
import type { StreamEvent } from '../api/sse'
import { STAGES, describeStatus, initialRun, reduceRun, stageSlots, type LiveRun } from './runState'

function play(events: StreamEvent[], from: LiveRun = initialRun()): LiveRun {
  return events.reduce(reduceRun, from)
}

describe('reduceRun', () => {
  it('starts empty and not done', () => {
    const run = initialRun()
    expect(run.done).toBe(false)
    expect(run.status).toBeNull()
    expect(run.stages).toEqual([])
  })

  it('records the run identity and the engine the backend reports', () => {
    const run = play([{ event: 'run', data: { run_id: 'run_1', conversation_id: 'cnv_1', user_message_id: 'msg_1', engine: 'deterministic', model: null } }])
    expect(run).toMatchObject({ runId: 'run_1', conversationId: 'cnv_1', userMessageId: 'msg_1', engine: 'deterministic', model: null })
  })

  it('keeps one entry per stage, ordered, with the latest status', () => {
    const run = play([
      { event: 'stage', data: { index: 2, key: 'context', name: 'Context retrieval', status: 'running' } },
      { event: 'stage', data: { index: 1, key: 'intent', name: 'Intent recognition', status: 'ok', detail: 'finance.overdue_invoices' } },
      { event: 'stage', data: { index: 2, key: 'context', name: 'Context retrieval', status: 'ok', duration_ms: 4 } },
    ])
    expect(run.stages.map((s) => [s.index, s.status])).toEqual([
      [1, 'ok'],
      [2, 'ok'],
    ])
  })

  it('ignores a malformed stage', () => {
    const before = initialRun()
    expect(reduceRun(before, { event: 'stage', data: { key: 'intent' } })).toBe(before)
  })

  it('stores the plan with its steps and tools', () => {
    const run = play([{ event: 'plan', data: { steps: [{ n: 1, text: 'List overdue invoices', tool: 'finance.list_invoices' }], tools: [{ name: 'finance.list_invoices', title: 'List invoices', module: 'finance', risk: 'read' }] } }])
    expect(run.plan?.steps).toHaveLength(1)
    expect(run.plan?.tools[0].risk).toBe('read')
  })

  it('updates a tool call in place until it is terminal, then starts a new row for a second call', () => {
    const run = play([
      { event: 'tool', data: { name: 'procurement.create_po', status: 'planned' } },
      { event: 'tool', data: { name: 'procurement.create_po', status: 'previewed' } },
      { event: 'tool', data: { name: 'procurement.create_po', status: 'started' } },
      { event: 'tool', data: { name: 'procurement.create_po', status: 'executed' } },
    ])
    expect(run.tools.map((t) => t.status)).toEqual(['previewed', 'executed'])
  })

  it('places blocks by index and replaces a block that is sent again', () => {
    const run = play([
      { event: 'block', data: { index: 1, block: { type: 'notice', tone: 'info', text: 'second' } } },
      { event: 'block', data: { index: 0, block: { type: 'notice', tone: 'info', text: 'first' } } },
      { event: 'block', data: { index: 1, block: { type: 'notice', tone: 'success', text: 'second, updated' } } },
    ])
    expect(run.blocks.map((b) => (b as { text: string }).text)).toEqual(['first', 'second, updated'])
  })

  it('holds the confirmation until the user decides; a preview is not a completed run', () => {
    const run = play([
      { event: 'confirmation', data: { run_id: 'run_1', tool: 'procurement.create_po', risk: 'high', token: 'tok_1', expires_at: '2026-12-10T10:15:00Z' } },
      { event: 'done', data: { status: 'awaiting_confirmation' } },
    ])
    expect(run.confirmation?.token).toBe('tok_1')
    expect(run.done).toBe(true)
    expect(run.status).toBe('awaiting_confirmation')
    expect(describeStatus(run.status).explanation).toMatch(/Nothing has been executed/)
  })

  it('takes the conversation id from the final message', () => {
    const run = play([{ event: 'message', data: { id: 'msg_2', conversation_id: 'cnv_7', role: 'assistant', text: 'Done.' } }])
    expect(run.conversationId).toBe('cnv_7')
    expect(run.message?.text).toBe('Done.')
  })

  it('finishes with the status and outcome from the done event', () => {
    const run = play([{ event: 'done', data: { status: 'awaiting_approval', outcome: 'submitted_for_approval' } }])
    expect([run.done, run.status, run.outcome]).toEqual([true, 'awaiting_approval', 'submitted_for_approval'])
  })

  it('marks the run failed on a stream error and never as completed', () => {
    const run = play([
      { event: 'stage', data: { index: 6, key: 'execution', name: 'Execution', status: 'running' } },
      { event: 'error', data: { code: 'tool_failed', message: 'The purchase order could not be saved.' } },
    ])
    expect(run.done).toBe(true)
    expect(run.status).toBe('failed')
    expect(run.error).toEqual({ code: 'tool_failed', message: 'The purchase order could not be saved.' })
    expect(describeStatus(run.status).label).toBe('Failed')
  })

  it('ignores events it does not know', () => {
    const before = play([{ event: 'run', data: { run_id: 'run_1' } }])
    expect(reduceRun(before, { event: 'heartbeat', data: {} })).toBe(before)
    expect(reduceRun(before, { event: 'block', data: { index: 0 } })).toBe(before)
  })
})

describe('stageSlots', () => {
  it('always returns the nine stages in order, pending until reported', () => {
    const slots = stageSlots([{ index: 3, key: 'permission', name: 'Permission validation', status: 'blocked', detail: 'Missing finance.read', duration_ms: 1 }])
    expect(slots).toHaveLength(9)
    expect(slots.map((s) => s.key)).toEqual(STAGES.map((s) => s.key))
    expect(slots[2]).toMatchObject({ status: 'blocked', detail: 'Missing finance.read' })
    expect(slots.filter((s) => s.status === 'pending')).toHaveLength(8)
    expect(stageSlots(null).every((s) => s.status === 'pending')).toBe(true)
  })
})

describe('describeStatus', () => {
  it.each([
    ['completed', undefined, 'Completed', 'ok'],
    ['completed', 'drafted', 'Drafted', 'ok'],
    ['completed', 'simulated', 'Simulated', 'warn'],
    ['completed', 'not_understood', 'Not understood', 'warn'],
    ['completed', 'not_connected', 'Not connected', 'warn'],
    ['needs_input', undefined, 'Needs your input', 'info'],
    ['awaiting_confirmation', undefined, 'Awaiting your confirmation', 'warn'],
    ['awaiting_approval', undefined, 'Awaiting approval', 'warn'],
    ['denied', undefined, 'Denied', 'danger'],
    ['failed', undefined, 'Failed', 'danger'],
    ['cancelled', undefined, 'Cancelled', 'neutral'],
    [null, undefined, 'Working', 'violet'],
  ])('%s / %s reads as "%s"', (status, outcome, label, tone) => {
    const info = describeStatus(status, outcome)
    expect([info.label, info.tone]).toEqual([label, tone])
  })

  it('never calls an approval-bound or denied run done', () => {
    expect(describeStatus('awaiting_approval').explanation).toMatch(/only after the approvers/)
    expect(describeStatus('denied').explanation).toMatch(/Nothing was read or changed/)
  })
})
