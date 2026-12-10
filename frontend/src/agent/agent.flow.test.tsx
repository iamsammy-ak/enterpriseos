import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { apiError, renderPage, sseResponse, stubFetch } from '../test/harness'
import { Thread } from './Conversation'
import { useConversation } from './useConversation'
import { useState } from 'react'

afterEach(() => vi.unstubAllGlobals())

function Workspace() {
  const [id, setId] = useState<string | null>(null)
  const convo = useConversation(id, setId)
  return <Thread convo={convo} userName="Stefan Novak" page={{ module: 'procurement', record_type: null, record_id: null }} empty={<p>Ask something</p>} />
}

const soon = new Date(Date.now() + 15 * 60_000).toISOString()
const stages = (upTo: number, last = 'ok') =>
  ['intent', 'context', 'permission', 'plan', 'tools', 'execution', 'verification', 'audit', 'response'].slice(0, upTo).map((key, i) => ({ index: i + 1, key, name: key, status: i + 1 === upTo ? last : 'ok', detail: '', duration_ms: 2 }))

const preview = {
  type: 'action_preview',
  title: 'Create purchase order',
  summary: '10 x Business laptop 14-inch from Vertex IT Distribution B.V.',
  tool: 'procurement.create_purchase_order',
  risk: 'high',
  fields: [{ label: 'Total', value: 12900, format: 'currency' }],
  approval: { required: true, policy_rule: 'Purchase order, above EUR 5,000 up to EUR 25,000: Procurement Manager', steps: [{ approver_role: 'procurement_manager', role_name: 'Procurement Manager', approvers: ['Luca Ferraro'] }] },
  confirmation: { run_id: 'run_1', token: 'tok_from_server', expires_at: soon },
}

function runOf(status: string, extra: Record<string, unknown> = {}) {
  return { id: 'run_1', conversation_id: 'cnv_1', status, outcome: null, engine: 'deterministic', engine_label: 'Deterministic engine: no language model connected', model: null, intent: 'procurement.create_purchase_order', confidence: 0.94, stages: stages(5, 'waiting'), plan: [{ n: 1, text: 'Create the purchase order', tool: 'procurement.create_purchase_order' }], tools: [], blocks: [preview], notes: [], suggestions: [], data_accessed: {}, confirmation: { expired: false }, approval: null, ...extra }
}

const previewMessage = { id: 'msg_2', conversation_id: 'cnv_1', role: 'assistant', run_id: 'run_1', text: 'I prepared the purchase order. Nothing has been created yet.', blocks: [preview], attachments: [], meta: {}, created_at: '2026-12-10T09:00:01Z' }
const userMessage = { id: 'msg_1', conversation_id: 'cnv_1', role: 'user', text: 'Create a purchase order for 10 laptops', blocks: [], attachments: [], meta: {}, created_at: '2026-12-10T09:00:00Z' }

const approvalBlock = {
  type: 'approval_status',
  request_id: 'apr_00060',
  number: 'APR-2026-0060',
  status: 'pending',
  title: 'PO-2026-0070 Business laptops',
  amount: 12900,
  waiting_for: ['Luca Ferraro'],
  waiting_for_role: 'Procurement Manager',
  steps: [{ position: 1, role_name: 'Procurement Manager', approvers: ['Luca Ferraro'], status: 'pending' }],
  link: '/approvals?request=apr_00060',
}
const resultMessage = { id: 'msg_3', conversation_id: 'cnv_1', role: 'assistant', run_id: 'run_1', text: 'Purchase order PO-2026-0070 is submitted and waits for approval.', blocks: [approvalBlock], attachments: [], meta: {}, created_at: '2026-12-10T09:01:00Z' }

describe('agent conversation: preview, confirmation, approval', () => {
  it('streams the run, waits for the confirmation and executes only after the user confirms', async () => {
    let confirmed = false
    const conversation = () => {
      const run = confirmed ? runOf('awaiting_approval', { outcome: 'submitted_for_approval', stages: stages(9), approval: approvalBlock }) : runOf('awaiting_confirmation')
      const messages = [userMessage, { ...previewMessage, run }, ...(confirmed ? [{ ...resultMessage, run }] : [])]
      return { id: 'cnv_1', title: 'Create a purchase order for 10 laptops', created_at: userMessage.created_at, updated_at: userMessage.created_at, message_count: messages.length, messages }
    }
    const backend = stubFetch([
      {
        method: 'POST',
        path: '/api/agent/ask',
        reply: () =>
          sseResponse([
            { event: 'run', data: { run_id: 'run_1', conversation_id: 'cnv_1', user_message_id: 'msg_1', engine: 'deterministic', model: null } },
            ...stages(5, 'waiting').map((s) => ({ event: 'stage', data: s })),
            { event: 'plan', data: { steps: [{ n: 1, text: 'Create the purchase order', tool: 'procurement.create_purchase_order' }], tools: [{ name: 'procurement.create_purchase_order', title: 'Create purchase order', module: 'procurement', risk: 'high' }] } },
            { event: 'tool', data: { name: 'procurement.create_purchase_order', title: 'Create purchase order', status: 'previewed', risk: 'high' } },
            { event: 'block', data: { index: 0, block: preview } },
            { event: 'confirmation', data: { run_id: 'run_1', token: 'tok_from_server', expires_at: soon } },
            { event: 'message', data: { ...previewMessage, run: runOf('awaiting_confirmation') } },
            { event: 'done', data: { status: 'awaiting_confirmation' } },
          ]),
      },
      { path: '/api/agent/conversations/cnv_1', reply: conversation },
      {
        method: 'POST',
        path: '/api/agent/runs/run_1/confirm',
        reply: () => {
          confirmed = true
          const run = runOf('awaiting_approval', { outcome: 'submitted_for_approval', stages: stages(9), approval: approvalBlock })
          return { run, message: { ...resultMessage, run } }
        },
      },
    ])

    renderPage(<Workspace />, { route: '/agent', path: '/agent', permissions: ['agent.use', 'procurement.po.prepare'] })
    expect(screen.getByText('Ask something')).toBeInTheDocument()

    const box = screen.getByLabelText('Message to the agent')
    fireEvent.change(box, { target: { value: 'Create a purchase order for 10 laptops' } })
    fireEvent.keyDown(box, { key: 'Enter' })

    await screen.findByTestId('confirmation-card')
    await waitFor(() => expect(screen.getByTestId('assistant-message')).toHaveAttribute('data-run-status', 'awaiting_confirmation'))
    const card = screen.getByTestId('confirmation-card')

    // The request carries the text and the page the user is on.
    const ask = backend.of('POST', '/api/agent/ask')[0].body as Record<string, unknown>
    expect(ask.text).toBe('Create a purchase order for 10 laptops')
    expect(ask.page).toEqual({ module: 'procurement', record_type: null, record_id: null })

    // A preview is not an execution: nothing was confirmed on the user's behalf.
    expect(backend.of('POST', /\/confirm$/)).toHaveLength(0)
    expect(card).toHaveTextContent('Preview: nothing has been executed')
    expect(screen.getByText('Awaiting your confirmation')).toBeInTheDocument()
    expect(screen.getByText('I prepared the purchase order. Nothing has been created yet.')).toBeInTheDocument()
    expect(within(screen.getByTestId('stage-timeline')).getAllByRole('listitem')).toHaveLength(9)

    fireEvent.click(await screen.findByRole('button', { name: 'Confirm and submit for approval' }))

    await waitFor(() => expect(backend.of('POST', '/api/agent/runs/run_1/confirm')).toHaveLength(1))
    expect(backend.of('POST', '/api/agent/runs/run_1/confirm')[0].body).toEqual({ token: 'tok_from_server' })

    expect(await screen.findByText('Purchase order PO-2026-0070 is submitted and waits for approval.')).toBeInTheDocument()
    expect(await screen.findByTestId('confirmation-resolved')).toHaveTextContent('Confirmed by you and submitted for approval.')
    expect(screen.getByText(/Waiting for Luca Ferraro \(Procurement Manager\)\. It has not taken effect yet\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Confirm and/ })).not.toBeInTheDocument()
  })

  it('shows the backend refusal and does not pretend the confirmation went through', async () => {
    const run = runOf('awaiting_confirmation')
    const backend = stubFetch([
      { method: 'POST', path: '/api/agent/ask', reply: () => sseResponse([{ event: 'run', data: { run_id: 'run_1', conversation_id: 'cnv_1', user_message_id: 'msg_1', engine: 'deterministic' } }, { event: 'block', data: { index: 0, block: preview } }, { event: 'message', data: { ...previewMessage, run } }, { event: 'done', data: { status: 'awaiting_confirmation' } }]) },
      { path: '/api/agent/conversations/cnv_1', reply: { id: 'cnv_1', title: 't', created_at: userMessage.created_at, updated_at: userMessage.created_at, message_count: 2, messages: [userMessage, { ...previewMessage, run }] } },
      { method: 'POST', path: '/api/agent/runs/run_1/confirm', reply: () => apiError(409, 'conflict', 'This confirmation has expired. Ask again for a fresh preview.') },
    ])
    renderPage(<Workspace />, { route: '/agent', path: '/agent' })
    const box = screen.getByLabelText('Message to the agent')
    fireEvent.change(box, { target: { value: 'Create a purchase order for 10 laptops' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm and submit for approval' }))
    expect(await screen.findByText('This confirmation has expired. Ask again for a fresh preview.')).toBeInTheDocument()
    await waitFor(() => expect(backend.of('POST', '/api/agent/runs/run_1/confirm')).toHaveLength(1))
    expect(screen.queryByText(/Confirmed by you/)).not.toBeInTheDocument()
    expect(screen.getByTestId('assistant-message')).toHaveAttribute('data-run-status', 'awaiting_confirmation')
  })

  it('a denied request reads as denied, with the missing permission from the backend', async () => {
    const denial = { type: 'notice', tone: 'denied', title: 'You cannot see payroll', text: 'Your role does not hold payroll.read.' }
    const run = runOf('denied', { blocks: [denial], stages: stages(3, 'blocked'), intent: 'hr.payroll_summary' })
    const message = { ...previewMessage, text: 'I cannot show payroll figures: your role is not allowed to see them.', blocks: [denial], run }
    stubFetch([
      { method: 'POST', path: '/api/agent/ask', reply: () => sseResponse([{ event: 'run', data: { run_id: 'run_1', conversation_id: 'cnv_1', user_message_id: 'msg_1', engine: 'deterministic' } }, ...stages(3, 'blocked').map((s) => ({ event: 'stage', data: s })), { event: 'block', data: { index: 0, block: denial } }, { event: 'message', data: message }, { event: 'done', data: { status: 'denied' } }]) },
      { path: '/api/agent/conversations/cnv_1', reply: { id: 'cnv_1', title: 't', created_at: userMessage.created_at, updated_at: userMessage.created_at, message_count: 2, messages: [{ ...userMessage, text: 'Show me the payroll summary' }, message] } },
    ])
    renderPage(<Workspace />, { route: '/agent', path: '/agent' })
    const box = screen.getByLabelText('Message to the agent')
    fireEvent.change(box, { target: { value: 'Show me the payroll summary' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    await waitFor(() => expect(screen.getByTestId('assistant-message')).toHaveAttribute('data-run-status', 'denied'))
    expect(screen.getByTestId('run-trace')).toHaveTextContent('Denied')
    expect(screen.getByRole('alert')).toHaveTextContent('Your role does not hold payroll.read.')
  })

  it('reports a refused stream instead of an empty answer', async () => {
    stubFetch([{ method: 'POST', path: '/api/agent/ask', reply: () => apiError(403, 'permission_denied', 'You may not use the agent.', { permission: 'agent.use' }) }])
    renderPage(<Workspace />, { route: '/agent', path: '/agent' })
    const box = screen.getByLabelText('Message to the agent')
    fireEvent.change(box, { target: { value: 'hello' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(await screen.findByRole('alert')).toHaveTextContent('You may not use the agent. (missing permission: agent.use)')
    expect(screen.queryByTestId('assistant-message')).not.toBeInTheDocument()
  })
})
