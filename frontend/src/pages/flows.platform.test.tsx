import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { apiError, page, renderPage, stubFetch } from '../test/harness'
import IntegrationsPage from './integrations/IntegrationsPage'
import WorkflowsPage from './workflows/WorkflowsPage'
import { fromFlow, toFlow } from './workflows/WorkflowEditor'
import SalesPage from './SalesPage'
import DocumentsPage from './DocumentsPage'
import AdminPage from './AdminPage'
import OperationsPage from './OperationsPage'
import { TaskBoard } from './ProjectsPage'
import type { Graph, Task } from '../api/types'

afterEach(() => vi.unstubAllGlobals())

/* ---------- Integrations ---------- */

describe('Integrations: a simulator is never shown as a connection', () => {
  const sap = {
    key: 'sap',
    name: 'SAP',
    category: 'ERP',
    description: 'Exchange purchase orders and supplier master data with SAP S/4HANA.',
    auth: 'oauth2',
    initials: 'SA',
    color: '#0A6ED1',
    mode: 'simulated',
    status: 'not_connected',
    simulated: false,
    working_mode: 'Demo simulator only: loads a small set of fixture records labelled Simulated. No real connection.',
    requires: ['an SAP communication arrangement with OAuth client credentials'],
    permissions: ['purchase orders'],
    directions: ['inbound', 'outbound'],
    record_types: ['purchase_orders'],
    file_import: false,
    simulator_available: true,
    fixture_records: 4,
    simulated_record_count: 0,
    simulated_records: {},
    config_fields: [],
    config: {},
    settings: { direction: 'inbound', frequency: 'manual', record_types: ['purchase_orders'] },
    frequencies: ['manual', 'hourly'],
    last_sync_at: null,
    last_error: null,
    connected_at: null,
    can_manage: true,
  }

  function open(permissions = ['integrations.manage']) {
    let state: Record<string, unknown> = sap
    const backend = stubFetch([
      { path: '/api/integrations', reply: () => ({ integrations: [state], counts: { [String(state.status)]: 1 }, categories: ['ERP'], sync_note: 'This version synchronises on demand only.' }) },
      { path: '/api/integrations/sap', reply: () => state },
      { path: '/api/integrations/sap/sync-runs', reply: [] },
      {
        method: 'POST',
        path: '/api/integrations/sap/simulate',
        reply: () => {
          state = { ...sap, status: 'simulated', simulated: true }
          return { ok: true, status: 'simulated', message: 'The SAP demo simulator is running. Nothing is connected to SAP.' }
        },
      },
      {
        method: 'POST',
        path: '/api/integrations/sap/sync',
        reply: () => {
          state = { ...state, simulated_record_count: 4, simulated_records: { purchase_orders: 4 }, last_sync_at: '2026-12-10T10:00:00Z' }
          return { ok: true, simulated: true, message: 'Loaded 4 fixture records labelled Simulated.', created: 4, run: { id: 'syn_1', mode: 'simulated' }, batch: null }
        },
      },
      {
        method: 'POST',
        path: '/api/integrations/sap/disconnect',
        reply: () => {
          state = sap
          return { ok: true, status: 'not_connected', message: 'Simulator stopped. 4 simulated records were removed.', removed: 4 }
        },
      },
    ])
    renderPage(<IntegrationsPage />, { route: '/integrations?connector=sap', path: '/integrations/*', permissions })
    return backend
  }

  it('starts the simulator, syncs fixtures and removes them, always labelled Simulated', async () => {
    const backend = open()
    const detail = await screen.findByTestId('integration-detail')
    expect(detail).toHaveAttribute('data-status', 'not_connected')
    expect(screen.getByTestId('integration-card')).toHaveTextContent('Not connected')
    // Nothing to sync or disconnect before anything is started.
    expect(screen.queryByTestId('sync-now')).not.toBeInTheDocument()

    fireEvent.click(screen.getByTestId('start-simulator'))
    await waitFor(() => expect(screen.getByTestId('integration-detail')).toHaveAttribute('data-status', 'simulated'))
    expect(screen.getByTestId('integration-message')).toHaveTextContent('Demo simulator started')
    expect(screen.getByText('Simulated: nothing is connected')).toBeInTheDocument()
    const statuses = screen.getAllByTestId('integration-status').filter((el) => el.getAttribute('data-status') !== null)
    expect(statuses.some((el) => el.getAttribute('data-status') === 'connected')).toBe(false)
    const card = screen.getByTestId('integration-card')
    expect(within(card).getByTestId('integration-status')).toHaveAttribute('data-status', 'simulated')
    expect(card).toHaveTextContent('Nothing is connected.')
    expect(card.className).toContain('border-dashed')

    expect(screen.getByTestId('sync-now')).toHaveTextContent('Run simulated sync')
    fireEvent.click(screen.getByTestId('sync-now'))
    await waitFor(() => expect(screen.getByTestId('integration-message')).toHaveTextContent('Simulated synchronisation finished'))
    expect(screen.getByTestId('integration-message')).toHaveTextContent('Loaded 4 fixture records labelled Simulated.')
    expect(await screen.findByText(/4 purchase orders\. They are removed when you stop the simulator/)).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('disconnect'))
    const confirm = await screen.findByRole('dialog', { name: 'Stop the SAP simulator?' })
    fireEvent.click(within(confirm).getByRole('button', { name: /Stop simulator/ }))
    await waitFor(() => expect(screen.getByTestId('integration-detail')).toHaveAttribute('data-status', 'not_connected'))
    expect(backend.of('POST', '/api/integrations/sap/disconnect')[0].body).toEqual({ remove_simulated_records: true })
    expect(screen.getByTestId('integration-message')).toHaveTextContent('4 simulated records were removed.')
  })

  it('a refused connection stays "needs configuration" and says why', async () => {
    stubFetch([
      { path: '/api/integrations', reply: { integrations: [{ ...sap, status: 'needs_configuration', last_error: 'SAP cannot be connected in this version.' }], counts: { needs_configuration: 1 }, categories: ['ERP'], sync_note: '' } },
      { path: '/api/integrations/sap', reply: { ...sap, status: 'needs_configuration', last_error: 'SAP cannot be connected in this version.' } },
      { path: '/api/integrations/sap/sync-runs', reply: [] },
    ])
    renderPage(<IntegrationsPage />, { route: '/integrations?connector=sap', path: '/integrations/*', permissions: ['integrations.manage'] })
    expect(await screen.findByTestId('integration-detail')).toHaveAttribute('data-status', 'needs_configuration')
    expect(screen.getByTestId('integration-card')).toHaveTextContent('Needs configuration')
    expect(screen.getByTestId('integration-card')).toHaveTextContent('SAP cannot be connected in this version.')
    expect(screen.queryByText('Connected')).not.toBeInTheDocument()
  })

  it('shows no connect controls to a role that cannot manage integrations', async () => {
    stubFetch([
      { path: '/api/integrations', reply: { integrations: [{ ...sap, can_manage: false }], counts: { not_connected: 1 }, categories: ['ERP'], sync_note: '' } },
      { path: '/api/integrations/sap', reply: { ...sap, can_manage: false } },
      { path: '/api/integrations/sap/sync-runs', reply: [] },
    ])
    renderPage(<IntegrationsPage />, { route: '/integrations?connector=sap', path: '/integrations/*', permissions: [] })
    expect(await screen.findByText('Only an administrator can connect, synchronise or disconnect integrations.')).toBeInTheDocument()
    expect(screen.queryByTestId('integration-actions')).not.toBeInTheDocument()
    // The Imports tab is locked with the permissions it needs.
    expect(screen.getByText('Imports').closest('[title]')).toHaveAttribute('title', expect.stringContaining('imports.finance'))
  })
})

/* ---------- Workflows ---------- */

describe('Workflow Automation', () => {
  const workflow = { id: 'wf_invoice_processing', name: 'Invoice processing', description: 'Invoice received, validate, approve, post.', category: 'finance', trigger_event: 'invoice.created', trigger_label: 'A supplier invoice is received', subject: 'invoice', subject_label: 'Invoice', steps: ['Extract information', 'Validate invoice', 'Request approval'], active: true, can_run: true, can_manage: false, run_count: 12, failed_count: 1, waiting_count: 2, last_run_at: '2026-12-09T08:10:00Z', graph: null, recent_runs: null }
  const failedRun = {
    id: 'wfr_00028',
    workflow_id: 'wf_invoice_processing',
    workflow_name: 'Invoice processing',
    category: 'finance',
    status: 'failed',
    trigger: 'event:invoice.created',
    subject_type: 'invoice',
    subject_label: 'SINV-2026-0188',
    started_by_name: 'Workflow engine (system)',
    waiting_approval_id: null,
    error: 'No matching purchase order was found.',
    summary: 'Invoice processing: failed at "Match purchase order".',
    restricted: false,
    started_at: '2026-12-06T08:20:00Z',
    finished_at: '2026-12-06T08:20:01Z',
    steps: [
      { id: 's1', position: 1, node_type: 'trigger', label: 'A supplier invoice is received', action: null, status: 'completed', output: null, error: null, started_at: '2026-12-06T08:20:00Z', duration_ms: 7 },
      { id: 's2', position: 2, node_type: 'action', label: 'Validate invoice', action: 'invoice.validate', status: 'completed', output: { valid: true, total: 4380 }, error: null, started_at: '2026-12-06T08:20:00Z', duration_ms: 12 },
      { id: 's3', position: 3, node_type: 'action', label: 'Match purchase order', action: 'invoice.match_po', status: 'failed', output: null, error: 'No matching purchase order was found.', started_at: '2026-12-06T08:20:00Z', duration_ms: 5 },
    ],
  }
  const catalogue = {
    node_types: [{ type: 'trigger', label: 'Trigger', description: 'Starts the run.' }],
    actions: [{ key: 'invoice.validate', label: 'Validate invoice', description: 'Checks totals.', type: 'action', subject: 'invoice' }],
    events: [{ event: 'invoice.created', label: 'A supplier invoice is received', subject: 'invoice' }],
    subjects: [{ key: 'invoice', label: 'Invoice' }],
    categories: ['finance', 'general'],
    operators: ['==', '<'],
    templates: [{ key: 'supplier_evaluation', name: 'Supplier evaluation', description: 'Evaluate a supplier and ask for a review below 70.', category: 'procurement', trigger_event: null, graph: { nodes: [], edges: [] } }],
  }

  it('lists workflows and templates, and offers templates only to those who may build', async () => {
    stubFetch([
      { path: '/api/workflows', reply: [workflow] },
      { path: '/api/workflows/catalogue', reply: catalogue },
    ])
    renderPage(<WorkflowsPage />, { route: '/workflows', path: '/workflows/*', permissions: [] })
    const card = await screen.findByTestId('workflow-card')
    expect(card).toHaveTextContent('Invoice processing')
    expect(card).toHaveTextContent('12 runs')
    expect(card).toHaveTextContent('2 waiting for approval')
    expect(card).toHaveTextContent('1 failed')
    const template = await screen.findByTestId('workflow-template')
    expect(template).toHaveTextContent('Supplier evaluation')
    expect(within(template).queryByRole('button', { name: /Use template/ })).not.toBeInTheDocument()
  })

  it('shows a failed run step by step with the error of the step that failed', async () => {
    stubFetch([
      { path: '/api/workflows', reply: [workflow] },
      { path: '/api/workflows/runs', reply: page([failedRun]) },
      { path: '/api/workflows/runs/wfr_00028', reply: failedRun },
    ])
    renderPage(<WorkflowsPage />, { route: '/workflows/runs?run=wfr_00028', path: '/workflows/*', permissions: [] })
    const run = await screen.findByTestId('workflow-run')
    expect(run).toHaveAttribute('data-status', 'failed')
    expect(run).toHaveTextContent('Invoice processing: failed at "Match purchase order".')
    expect(run).toHaveTextContent('Event invoice.created')
    const steps = within(screen.getByTestId('workflow-steps')).getAllByRole('listitem')
    expect(steps.map((s) => s.getAttribute('data-status'))).toEqual(['completed', 'completed', 'failed'])
    expect(steps[2]).toHaveTextContent('No matching purchase order was found.')
    expect(steps[1]).toHaveTextContent('Total: 4380')
  })

  it('hides the steps of a run the role may not inspect', async () => {
    stubFetch([
      { path: '/api/workflows', reply: [workflow] },
      { path: '/api/workflows/runs', reply: page([{ ...failedRun, restricted: true, steps: null }]) },
      { path: '/api/workflows/runs/wfr_00028', reply: { ...failedRun, restricted: true, steps: null } },
    ])
    renderPage(<WorkflowsPage />, { route: '/workflows/runs?run=wfr_00028', path: '/workflows/*', permissions: [] })
    expect(await screen.findByText('The step details of this run are restricted for your role.')).toBeInTheDocument()
    expect(screen.queryByTestId('workflow-steps')).not.toBeInTheDocument()
  })

  it('converts a graph to the canvas and back without losing steps, branches or settings', () => {
    const graph: Graph = {
      nodes: [
        { id: 'trigger', type: 'trigger', label: 'Run manually', subject: 'supplier', position: { x: 40, y: 120 } },
        { id: 'evaluate', type: 'action', label: 'Evaluate deliveries and quality', action: 'procurement.evaluate_supplier', config: {}, position: { x: 270, y: 120 } },
        { id: 'check', type: 'condition', label: 'Score below 70?', config: { field: 'score', op: '<', value: 70 }, position: { x: 500, y: 120 } },
        { id: 'review', type: 'approval', label: 'Ask Procurement to review', action: 'approval.request', config: { role: 'procurement_manager' }, position: { x: 730, y: 240 } },
        { id: 'end', type: 'end', label: 'Done', position: { x: 960, y: 120 } },
      ],
      edges: [
        { id: 'e1', source: 'trigger', target: 'evaluate' },
        { id: 'e2', source: 'evaluate', target: 'check' },
        { id: 'e3', source: 'check', target: 'review', condition: 'true' },
        { id: 'e4', source: 'check', target: 'end', condition: 'false' },
        { id: 'e5', source: 'review', target: 'end' },
      ],
    } as unknown as Graph
    const flow = toFlow(graph, false)
    expect(flow.nodes).toHaveLength(5)
    expect(flow.edges.find((e) => e.id === 'e3')).toMatchObject({ sourceHandle: 'true', label: 'true' })
    expect(fromFlow(flow.nodes, flow.edges)).toEqual(graph)
  })
})

/* ---------- Sales ---------- */

describe('Sales & CRM: pipeline board', () => {
  const deal = { id: 'dl_1', title: 'Alpine Retail Group: energy analytics add-on', customer: 'Alpine Retail Group', customer_id: 'cus_alpine', owner: 'Niklas Bauer', value: 228000, stage: 'proposal', probability: 50, weighted_value: 114000, expected_close: '2027-02-19', simulated: false }
  const pipeline = (canManage: boolean) => ({
    stages: [
      { stage: 'lead', count: 0, value: 0, weighted_value: 0, probability: 10 },
      { stage: 'qualified', count: 0, value: 0, weighted_value: 0, probability: 25 },
      { stage: 'proposal', count: 1, value: 228000, weighted_value: 114000, probability: 50 },
      { stage: 'negotiation', count: 0, value: 0, weighted_value: 0, probability: 75 },
    ],
    open_deals: 1,
    open_value: 228000,
    weighted_value: 114000,
    won_12_months: 28,
    won_value_12_months: 4048000,
    win_rate_pct: 80,
    can_manage: canManage,
  })
  const forecast = { months: [{ month: '2027-02', label: 'Feb 2027', deals: 1, value: 228000, weighted_value: 114000 }], weighted_total: 114000, note: 'Weighted by stage probability.' }

  it('moves a deal through the backend and shows the stage it reports', async () => {
    let current = deal
    const backend = stubFetch([
      { path: '/api/sales/pipeline', reply: pipeline(true) },
      { path: '/api/sales/deals', reply: () => page([current]) },
      { path: '/api/sales/forecast', reply: forecast },
      {
        method: 'POST',
        path: '/api/sales/deals/dl_1/move',
        reply: (call) => {
          current = { ...deal, stage: (call.body as { stage: string }).stage, probability: 75 }
          return current
        },
      },
    ])
    renderPage(<SalesPage />, { route: '/sales', path: '/sales/*', permissions: ['sales.read', 'sales.manage'] })

    const board = await screen.findByTestId('pipeline-board')
    const column = (stage: string) => board.querySelector(`[data-stage="${stage}"]`) as HTMLElement
    await waitFor(() => expect(within(column('proposal')).getByTestId('deal-card')).toHaveTextContent('Alpine Retail Group: energy analytics add-on'))
    expect(await screen.findByText(/228,000/, { selector: 'div' })).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(`Move ${deal.title}`), { target: { value: 'negotiation' } })
    await waitFor(() => expect(within(column('negotiation')).queryByTestId('deal-card')).toBeInTheDocument())
    expect(backend.of('POST', '/api/sales/deals/dl_1/move')[0].body).toEqual({ stage: 'negotiation' })
    expect(within(column('proposal')).queryByTestId('deal-card')).not.toBeInTheDocument()
  })

  it('keeps the deal where it is when the backend refuses the move', async () => {
    stubFetch([
      { path: '/api/sales/pipeline', reply: pipeline(true) },
      { path: '/api/sales/deals', reply: page([deal]) },
      { path: '/api/sales/forecast', reply: forecast },
      { method: 'POST', path: '/api/sales/deals/dl_1/move', reply: () => apiError(403, 'permission_denied', "Only the Sales department's manager can change customers and deals.", { permission: 'sales.manage' }) },
    ])
    renderPage(<SalesPage />, { route: '/sales', path: '/sales/*', permissions: ['sales.read'] })
    fireEvent.change(await screen.findByLabelText(`Move ${deal.title}`), { target: { value: 'won' } })
    expect(await screen.findByTestId('error-banner')).toHaveTextContent("Only the Sales department's manager can change customers and deals.")
    const board = screen.getByTestId('pipeline-board')
    expect(within(board.querySelector('[data-stage="proposal"]') as HTMLElement).getByTestId('deal-card')).toBeInTheDocument()
  })

  it('is read-only for people outside the Sales department', async () => {
    stubFetch([
      { path: '/api/sales/pipeline', reply: pipeline(false) },
      { path: '/api/sales/deals', reply: page([deal]) },
      { path: '/api/sales/forecast', reply: forecast },
    ])
    renderPage(<SalesPage />, { route: '/sales', path: '/sales/*', permissions: ['sales.read'] })
    expect(await screen.findByTestId('deal-card')).toBeInTheDocument()
    expect(screen.getByText('Only the Sales department can move deals.')).toBeInTheDocument()
    expect(screen.queryByLabelText(`Move ${deal.title}`)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New deal' })).not.toBeInTheDocument()
  })

  it('shows one no-access state when the role cannot read sales', async () => {
    stubFetch([{ path: /^\/api\/sales\//, reply: () => apiError(403, 'permission_denied', 'You are not allowed to see customers and deals.', { permission: 'sales.read' }) }])
    renderPage(<SalesPage />, { route: '/sales', path: '/sales/*', permissions: [] })
    expect(await screen.findByText("You don't have access to this")).toBeInTheDocument()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(screen.getByRole('alert')).toHaveTextContent('Missing permission: sales.read')
    expect(screen.queryByTestId('pipeline-board')).not.toBeInTheDocument()
  })

  it('says so when the address matches no section, instead of showing an empty page', async () => {
    stubFetch([])
    renderPage(<SalesPage />, { route: '/sales/no-such-section', path: '/sales/*', permissions: ['sales.read'] })
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to Sales & CRM' })).toHaveAttribute('href', '/sales')
  })
})

/* ---------- Documents ---------- */

describe('Documents', () => {
  const doc = { id: 'doc_00006', title: 'Supplier invoice Vertex 2026-11', filename: 'vertex-invoice.txt', size: 2048, doc_type: 'invoice', classification: 'internal', department: 'Finance', department_id: 'dep_finance', owner: 'Sofia Ricci', owner_id: 'emp_sofia_ricci', created_at: '2026-11-20T09:00:00Z', linked_type: 'purchase_order', linked_id: 'po_00061', readable: true, snippet: null, source: 'seed' }

  it('opens a document with its text and extracted fields; only the owner or a manager may change it', async () => {
    stubFetch([
      { path: '/api/documents', reply: page([doc]) },
      { path: '/api/documents/doc_00006', reply: { ...doc, text: 'INVOICE 2026-11\nTotal due: EUR 4,380.00', extracted: { invoice_number: 'VX-2026-1104', total: 4380 } } },
    ])
    renderPage(<DocumentsPage />, { route: '/documents/doc_00006', path: '/documents/:id', permissions: ['documents.read'] })
    expect(await screen.findByTestId('document-text')).toHaveTextContent('Total due: EUR 4,380.00')
    expect(screen.getByText('VX-2026-1104')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Purchase order po_00061/ })).toHaveAttribute('href', '/procurement/purchase-orders/po_00061')
    expect(screen.getByRole('link', { name: /Download/ })).toHaveAttribute('href', '/api/documents/doc_00006/download')
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Classify and link' })).not.toBeInTheDocument()
  })

  it('searches on the server and says when the text of a file cannot be read', async () => {
    const backend = stubFetch([
      { path: '/api/documents', reply: (call) => page<unknown>(call.query.get('q') ? [{ ...doc, snippet: '...Total due: EUR 4,380.00...' }] : [doc]) },
      { path: '/api/documents/doc_00006', reply: { ...doc, readable: false, text: null, extracted: null } },
    ])
    renderPage(<DocumentsPage />, { route: '/documents/doc_00006?q=total', path: '/documents/:id', permissions: ['documents.read'] })
    expect(await screen.findByText('...Total due: EUR 4,380.00...')).toBeInTheDocument()
    expect(backend.of('GET', '/api/documents')[0].query.get('q')).toBe('total')
    expect(await screen.findByText(/The text of this file could not be read/)).toBeInTheDocument()
  })

  it('names the clearance that is missing for a classified document', async () => {
    stubFetch([
      { path: '/api/documents', reply: page([]) },
      { path: '/api/documents/doc_00009', reply: () => apiError(403, 'permission_denied', 'This document is confidential.', { permission: 'documents.confidential' }) },
    ])
    renderPage(<DocumentsPage />, { route: '/documents/doc_00009', path: '/documents/:id', permissions: ['documents.read'] })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("You don't have access to this")
    expect(alert).toHaveTextContent('Missing permission: documents.confidential')
    expect(screen.queryByTestId('document-text')).not.toBeInTheDocument()
  })
})

/* ---------- Administration ---------- */

describe('Administration: model provider and key', () => {
  const STORED = 'stored-key-that-must-never-be-rendered'
  const status = (configured: boolean) => ({
    engine: configured ? 'model' : 'deterministic',
    configured,
    active: configured ? { provider: 'openai', model: 'example-model-1' } : null,
    label: configured ? 'Language model: example-model-1 plans and phrases; tools run in code' : 'Deterministic engine: no language model connected',
    providers: [
      { id: 'openai', name: 'OpenAI', needs_key: true, configured, key_hint: configured ? 'ends in 9f2c' : null, key_source: configured ? 'settings' : null, base_url: null },
      { id: 'ollama', name: 'Ollama (local)', needs_key: false, configured: false, key_hint: null, key_source: null, base_url: 'http://127.0.0.1:11434/v1' },
    ],
    note: 'A model, when connected, only plans and phrases; tools still execute under the signed-in user.',
  })

  it('never displays a stored key: the field is empty, masked and write-only', async () => {
    stubFetch([{ path: '/api/settings/model', reply: status(true) }])
    const { container } = renderPage(<AdminPage />, { route: '/admin/model', path: '/admin/*', permissions: ['admin.manage'] })
    const input = (await screen.findByTestId('api-key-input')) as HTMLInputElement
    expect(input.value).toBe('')
    expect(input.type).toBe('password')
    expect(input.placeholder).toMatch(/Stored \(hidden\)/)
    expect(screen.getByText(/A key is stored \(ends in 9f2c\).* It is never displayed\./)).toBeInTheDocument()
    expect(container.ownerDocument.body.innerHTML).not.toContain(STORED)
    expect(screen.getByTestId('engine-chip')).toHaveTextContent('example-model-1')
    expect(screen.getByLabelText('Model name')).toHaveValue('example-model-1')
  })

  it('sends a typed key once, then clears the field and reports what the backend says', async () => {
    let configured = false
    const backend = stubFetch([
      { path: '/api/settings/model', reply: () => status(configured) },
      {
        method: 'PUT',
        path: '/api/settings/model',
        reply: () => {
          configured = true
          return status(true)
        },
      },
      { method: 'POST', path: '/api/settings/model/test', reply: { ok: false, message: 'The provider rejected the key.', latency_ms: 0 } },
    ])
    renderPage(<AdminPage />, { route: '/admin/model', path: '/admin/*', permissions: ['admin.manage'] })
    const input = (await screen.findByTestId('api-key-input')) as HTMLInputElement
    expect(input.placeholder).toBe('Paste your API key')
    expect(screen.getByTestId('engine-chip')).toHaveTextContent('Deterministic engine')
    const save = screen.getByRole('button', { name: 'Save and use this model' })
    expect(save).toBeDisabled()
    // Testing needs a stored key first.
    expect(screen.getByRole('button', { name: 'Test connection' })).toBeDisabled()

    fireEvent.change(screen.getByLabelText('Model name'), { target: { value: 'example-model-1' } })
    fireEvent.change(input, { target: { value: 'typed-test-key' } })
    fireEvent.click(save)

    await waitFor(() => expect(backend.of('PUT', '/api/settings/model')).toHaveLength(1))
    expect(backend.of('PUT', '/api/settings/model')[0].body).toEqual({ provider: 'openai', model: 'example-model-1', api_key: 'typed-test-key' })
    await waitFor(() => expect((screen.getByTestId('api-key-input') as HTMLInputElement).value).toBe(''))
    expect(await screen.findByText(/A key is stored/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Test connection' }))
    const result = await screen.findByTestId('model-test-result')
    expect(result).toHaveTextContent('The model did not answer')
    expect(result).toHaveTextContent('The provider rejected the key.')
  })
})

describe('Administration: users, roles and autonomy', () => {
  it('changes a role through the backend and shows a refusal as refused', async () => {
    const users = [
      { id: 'usr_tom_becker', name: 'Tom Becker', email: 'tom.becker@novatech.example', title: 'Engineer', role: 'employee', role_name: 'Employee', employee_id: 'emp_tom_becker', department: 'Engineering' },
      { id: 'usr_test', name: 'Test User', email: 'test@novatech.example', title: 'Admin', role: 'administrator', role_name: 'Administrator', employee_id: 'emp_test', department: 'Operations' },
    ]
    const backend = stubFetch([
      { path: '/api/admin/users', reply: () => users },
      {
        method: 'PATCH',
        path: '/api/admin/users/usr_tom_becker',
        reply: () => {
          users[0] = { ...users[0], role: 'finance_manager', role_name: 'Finance Manager' }
          return users[0]
        },
      },
      { method: 'PATCH', path: '/api/admin/users/usr_test', reply: () => apiError(409, 'conflict', 'The last administrator cannot be removed.') },
    ])
    renderPage(<AdminPage />, { route: '/admin', path: '/admin/*', permissions: ['admin.manage'], user: { id: 'usr_test' } })

    fireEvent.change(await screen.findByLabelText('Role of Tom Becker'), { target: { value: 'finance_manager' } })
    await waitFor(() => expect(screen.getByLabelText('Role of Tom Becker')).toHaveValue('finance_manager'))
    expect(backend.of('PATCH', '/api/admin/users/usr_tom_becker')[0].body).toEqual({ role: 'finance_manager' })

    fireEvent.change(screen.getByLabelText('Role of Test User'), { target: { value: 'employee' } })
    expect(await screen.findByTestId('error-banner')).toHaveTextContent('The last administrator cannot be removed.')
    // The select shows what the server holds, not what was clicked.
    expect(screen.getByLabelText('Role of Test User')).toHaveValue('administrator')
  })

  it('locks the tiers the backend marks as not configurable', async () => {
    const autonomy = {
      tiers: [
        { tier: 'read', mode: 'auto', options: ['auto'], description: 'Reads run immediately.' },
        { tier: 'medium', mode: 'confirm', options: ['confirm', 'auto'], description: 'Creates an obligation.' },
        { tier: 'high', mode: 'confirm_and_approval', options: ['confirm_and_approval'], description: 'Always a confirmation and the approval chain.' },
      ],
      confirmation_minutes: 15,
      can_edit: true,
    }
    const backend = stubFetch([
      { path: '/api/admin/autonomy', reply: autonomy },
      { method: 'PUT', path: '/api/admin/autonomy', reply: { ...autonomy, tiers: autonomy.tiers.map((t) => (t.tier === 'medium' ? { ...t, mode: 'auto' } : t)) } },
    ])
    renderPage(<AdminPage />, { route: '/admin/autonomy', path: '/admin/*', permissions: ['admin.manage'] })
    expect(await screen.findByLabelText('High risk mode')).toBeDisabled()
    expect(screen.getByLabelText('High risk mode')).toHaveValue('confirm_and_approval')
    expect(screen.getByLabelText('Read risk mode')).toBeDisabled()
    const save = screen.getByRole('button', { name: 'Save autonomy settings' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Medium risk mode'), { target: { value: 'auto' } })
    fireEvent.click(save)
    await waitFor(() => expect(backend.of('PUT', '/api/admin/autonomy')).toHaveLength(1))
    expect(backend.of('PUT', '/api/admin/autonomy')[0].body).toEqual({ medium: 'auto' })
  })

  it('locks every tab for a role without administration rights', async () => {
    stubFetch([])
    renderPage(<AdminPage />, { route: '/admin/system', path: '/admin/*', permissions: [] })
    expect(await screen.findByText('Users and roles')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Permissions' })).not.toBeInTheDocument()
    expect(screen.getByText('Permissions').closest('[title]')).toHaveAttribute('title', expect.stringContaining('admin.manage'))
  })
})

/* ---------- Operations and Projects ---------- */

describe('Operations: bottlenecks', () => {
  it('lists the findings the rules produced and filters them by severity', async () => {
    stubFetch([
      {
        path: '/api/operations/bottlenecks',
        reply: {
          findings: [
            { kind: 'overdue_delivery', severity: 'high', count: 3, title: '3 deliveries are overdue', detail: 'Oldest is 9 days late.', link: '/procurement/deliveries?state=overdue' },
            { kind: 'blocked_tasks', severity: 'medium', count: 2, title: '2 tasks are blocked', detail: null, link: '/projects/tasks?status=blocked' },
          ],
          by_severity: { high: 1, medium: 1 },
        },
      },
    ])
    renderPage(<OperationsPage />, { route: '/operations', path: '/operations/*', permissions: ['operations.read'] })
    const list = await screen.findByTestId('bottlenecks')
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(within(list).getByRole('link', { name: '3 deliveries are overdue' })).toHaveAttribute('href', '/procurement/deliveries?state=overdue')
    fireEvent.click(screen.getByRole('tab', { name: /Medium/ }))
    expect(within(screen.getByTestId('bottlenecks')).getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByTestId('bottlenecks')).toHaveTextContent('2 tasks are blocked')
  })
})

describe('Projects: task board', () => {
  const task = (id: string, status: string, extra: Record<string, unknown> = {}) => ({ id, number: `TSK-${id}`, title: `Task ${id}`, status, priority: 'medium', assignee: 'Tom Becker', due_date: '2026-12-20', overdue: false, simulated: false, ...extra }) as unknown as Task

  it('moves a task through the backend; tasks the user may not edit have no controls', async () => {
    const backend = stubFetch([{ method: 'PATCH', path: '/api/tasks/t1', reply: task('t1', 'in_progress') }])
    renderPage(<TaskBoard tasks={[task('t1', 'todo'), task('t2', 'todo', { overdue: true, days_overdue: 4 })]} canEdit={(t) => t.id === 't1'} />, { route: '/projects/p', path: '/projects/p', permissions: [] })
    const board = await screen.findByTestId('task-board')
    await waitFor(() => expect(within(board).getAllByTestId('task-card')).toHaveLength(2))
    expect(within(board).getByText('4 days overdue')).toBeInTheDocument()
    expect(screen.queryByLabelText('Status of TSK-t2')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Status of TSK-t1'), { target: { value: 'in_progress' } })
    await waitFor(() => expect(backend.of('PATCH', '/api/tasks/t1')).toHaveLength(1))
    expect(backend.of('PATCH', '/api/tasks/t1')[0].body).toEqual({ status: 'in_progress' })
  })
})
