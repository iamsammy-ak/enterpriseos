import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ActionPreviewBlock, ApprovalStatusBlock, ComparisonBlock, ResultBlock, TableBlock } from '../api/types'
import { BlockView, ConfirmationCard, type BlockContext } from './blocks'

function show(element: ReactElement) {
  return render(<MemoryRouter>{element}</MemoryRouter>)
}

function showBlock(block: ResultBlock, context?: BlockContext) {
  return show(<BlockView block={block} context={context} />)
}

const invoices: TableBlock = {
  type: 'table',
  title: 'Overdue invoices',
  columns: [
    { key: 'number', label: 'Invoice', type: 'text' },
    { key: 'customer', label: 'Customer', type: 'text' },
    { key: 'balance', label: 'Open balance', type: 'currency' },
    { key: 'status', label: 'Status', type: 'status' },
  ],
  rows: [
    { number: 'INV-2026-0311', customer: 'Alpine Retail Group', balance: 48200, status: 'overdue' },
    { number: 'INV-2026-0298', customer: 'Solara Hotels', balance: 12750, status: 'overdue' },
    { number: 'INV-2026-0305', customer: 'Baltic Harbor Offices', balance: 30100, status: 'partially_paid' },
  ],
  row_count: 3,
  total_rows: 14,
  truncated: true,
  totals: { balance: 91050 },
  link: '/finance/invoices?status=overdue',
  note: 'Balances are net of payments received.',
}

describe('kpis block', () => {
  it('shows each figure in the format the backend names', () => {
    showBlock({
      type: 'kpis',
      title: 'Cash position',
      items: [
        { label: 'Revenue', value: 412000, format: 'currency', detail: 'This month' },
        { label: 'Gross margin', value: 61.5, format: 'percent' },
        { label: 'Open invoices', value: 37, format: 'number' },
        { label: 'Overdue', value: 91050, format: 'currency', tone: 'danger' },
        { label: 'Not available', value: null },
      ],
    })
    const section = screen.getByRole('region', { name: 'Cash position' })
    expect(within(section).getByText(/412,000/)).toBeInTheDocument()
    expect(within(section).getByText(/61\.5\s?%/)).toBeInTheDocument()
    expect(within(section).getByText('37')).toBeInTheDocument()
    expect(within(section).getByText('This month')).toBeInTheDocument()
    expect(within(section).getByText(/91,050/).className).toContain('text-danger')
    // A missing value is a dash, never a zero.
    expect(within(section).getByText('Not available').nextElementSibling).toHaveTextContent('–')
  })
})

describe('table block', () => {
  it('renders columns, rows, totals, the truncation note and the module link', () => {
    showBlock(invoices, { runId: 'run_42', blockIndex: 1 })
    expect(screen.getByText('Overdue invoices')).toBeInTheDocument()
    expect(screen.getByText('14 rows')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Invoice', 'Customer', 'Open balance', 'Status'])
    expect(screen.getAllByRole('row')).toHaveLength(1 + 3 + 1)
    expect(screen.getByText('Total')).toBeInTheDocument()
    expect(screen.getByText(/91,050/)).toBeInTheDocument()
    expect(screen.getByText(/Showing 3 of 14 rows/)).toBeInTheDocument()
    expect(screen.getByText('Balances are net of payments received.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open in Finance/ })).toHaveAttribute('href', '/finance/invoices?status=overdue')
    // The export of a run's table comes from the server, addressed by run and block.
    expect(screen.getByRole('link', { name: 'CSV' })).toHaveAttribute('href', '/api/agent/runs/run_42/blocks/1/export?format=csv')
  })

  it('sorts by a column and reverses on the second click', () => {
    showBlock(invoices)
    const firstCells = () => screen.getAllByRole('row').slice(1, 4).map((row) => within(row).getAllByRole('cell')[0].textContent)
    expect(firstCells()).toEqual(['INV-2026-0311', 'INV-2026-0298', 'INV-2026-0305'])
    fireEvent.click(screen.getByRole('button', { name: 'Open balance' }))
    expect(firstCells()).toEqual(['INV-2026-0298', 'INV-2026-0305', 'INV-2026-0311'])
    expect(screen.getByRole('columnheader', { name: 'Open balance' })).toHaveAttribute('aria-sort', 'ascending')
    fireEvent.click(screen.getByRole('button', { name: 'Open balance' }))
    expect(firstCells()).toEqual(['INV-2026-0311', 'INV-2026-0305', 'INV-2026-0298'])
  })

  it('says when there are no rows', () => {
    showBlock({ ...invoices, rows: [], totals: null, truncated: false, total_rows: 0 })
    expect(screen.getByText('No rows.')).toBeInTheDocument()
    expect(screen.getByText('0 rows')).toBeInTheDocument()
  })
})

describe('chart block', () => {
  it('offers the same data as a table', () => {
    showBlock({
      type: 'chart',
      title: 'Revenue by month',
      kind: 'bar',
      x_key: 'month',
      series: [{ key: 'revenue', label: 'Revenue', format: 'currency' }],
      data: [
        { month: 'Oct 2026', revenue: 380000 },
        { month: 'Nov 2026', revenue: 401500 },
      ],
    })
    expect(screen.getByText('Revenue by month')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Table' }))
    expect(screen.getByText('Nov 2026')).toBeInTheDocument()
    expect(screen.getByText(/401,500/)).toBeInTheDocument()
  })

  it('says so when the period has no data', () => {
    showBlock({ type: 'chart', title: 'Spend', kind: 'line', x_key: 'month', series: [{ key: 'spend', label: 'Spend' }], data: [] })
    expect(screen.getByText('No data for this period.')).toBeInTheDocument()
  })
})

describe('comparison block', () => {
  const comparison: ComparisonBlock = {
    type: 'comparison',
    title: 'Supplier comparison: 27-inch monitor',
    criteria: [
      { key: 'price', label: 'Unit price', direction: 'lower', format: 'currency' },
      { key: 'delivery_days', label: 'Delivery time', direction: 'lower', format: 'days' },
    ],
    weights: { price: 60, delivery_days: 40 },
    items: [
      { id: 'quo_2', number: 'QUO-2026-0023', name: 'Lumen Workspace Ltd', values: { price: 205, delivery_days: 12 }, scores: { price: 100, delivery_days: 0 }, total_score: 60, rank: 2, recommended: false },
      { id: 'quo_1', number: 'QUO-2026-0022', name: 'Vertex IT Distribution B.V.', values: { price: 219, delivery_days: 6 }, scores: { price: 48, delivery_days: 100 }, total_score: 68.8, rank: 1, recommended: true },
    ],
    recommendation: { number: 'QUO-2026-0022', name: 'Vertex IT Distribution B.V.', total_score: 68.8, reasons: ['Highest weighted score: 68.8 out of 100.', 'Best on delivery time.'] },
    price_basis: 'unit price, net',
  }

  it('shows the recommendation with its reasons, and every score and weight', () => {
    showBlock(comparison)
    expect(screen.getByText(/Recommended: Vertex IT Distribution B\.V\./)).toBeInTheDocument()
    expect(screen.getByText('Best on delivery time.')).toBeInTheDocument()
    // Columns are ordered by rank, not by the order the backend listed them.
    const headers = screen.getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers[2]).toContain('Vertex IT Distribution B.V.')
    expect(headers[3]).toContain('Lumen Workspace Ltd')
    const price = screen.getByRole('row', { name: /Unit price/ })
    expect(within(price).getByText('60%')).toBeInTheDocument()
    expect(within(price).getByText('score 48')).toBeInTheDocument()
    expect(within(price).getByText('score 100')).toBeInTheDocument()
    const total = screen.getByRole('row', { name: /Weighted score/ })
    expect(within(total).getByText('rank 1').parentElement).toHaveTextContent('68.8')
    expect(screen.getByText(/Price basis: unit price, net\./)).toBeInTheDocument()
  })

  it('states that no recommendation was made instead of inventing one', () => {
    showBlock({ ...comparison, recommendation: null, items: comparison.items.map((i) => ({ ...i, recommended: false })) })
    expect(screen.queryByText(/Recommended:/)).not.toBeInTheDocument()
    expect(screen.getByText(/No recommendation was made\./)).toBeInTheDocument()
  })
})

describe('record block', () => {
  it('shows the fields, the status and a link to the record', () => {
    showBlock({
      type: 'record',
      title: 'Purchase order PO-2026-0070',
      status: 'pending_approval',
      fields: [
        { label: 'Supplier', value: 'Vertex IT Distribution B.V.' },
        { label: 'Total', value: 12900, format: 'currency' },
        { label: 'Requested on', value: '2026-12-10', format: 'date' },
      ],
      link: '/procurement/purchase-orders/po_00070',
    })
    expect(screen.getByText('Purchase order PO-2026-0070')).toBeInTheDocument()
    expect(screen.getByText('Pending approval')).toBeInTheDocument()
    expect(screen.getByText(/12,900/)).toBeInTheDocument()
    expect(screen.getByText('10 Dec 2026')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open in Procurement/ })).toHaveAttribute('href', '/procurement/purchase-orders/po_00070')
    expect(screen.queryByText('Simulated')).not.toBeInTheDocument()
  })

  it('shows a bare ISO day in a field as an en-GB date', () => {
    showBlock({ type: 'record', title: 'Supplier invoice', fields: [{ label: 'Due date', value: '2026-12-12' }] })
    expect(screen.getByText('12 Dec 2026')).toBeInTheDocument()
  })

  it('marks a pending status as a snapshot once the approval has been decided', () => {
    showBlock({ type: 'record', title: 'Purchase order PO-2026-0070', status: 'pending_approval', fields: [] }, { liveApproval: { type: 'approval_status', request_id: 'apr_1', status: 'approved' } })
    expect(screen.getByText('Pending approval when this was written')).toBeInTheDocument()
  })

  it('labels a record that came from a simulator', () => {
    showBlock({ type: 'record', title: 'Supplier from SAP', fields: [{ label: 'Name', value: 'Demo GmbH' }], simulated: true })
    expect(screen.getByText('Simulated')).toBeInTheDocument()
  })
})

describe('report block', () => {
  it('renders sections with their tables and download links, and collapses', () => {
    showBlock({
      type: 'report',
      title: 'Weekly operations report',
      downloads: [
        { label: 'Markdown', format: 'md', url: '/api/operations/weekly-report?format=md' },
        { label: 'Excel', format: 'xlsx', url: '/api/operations/weekly-report?format=xlsx' },
      ],
      sections: [
        { heading: 'Summary', text: 'Three projects are at risk.' },
        { heading: 'Delayed projects', table: { type: 'table', columns: [{ key: 'name', label: 'Project' }], rows: [{ name: 'Alpine rollout' }] } },
      ],
    })
    expect(screen.getByText('Three projects are at risk.')).toBeInTheDocument()
    expect(screen.getByText('Alpine rollout')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Excel' })).toHaveAttribute('href', '/api/operations/weekly-report?format=xlsx')
    fireEvent.click(screen.getByRole('button', { name: 'Collapse' }))
    expect(screen.queryByText('Three projects are at risk.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Expand' })).toHaveAttribute('aria-expanded', 'false')
  })

  it('falls back to the plain text when there are no sections', () => {
    showBlock({ type: 'report', title: 'Note', markdown: 'Nothing to report this week.' })
    expect(screen.getByText('Nothing to report this week.')).toBeInTheDocument()
  })
})

describe('notice block', () => {
  it('announces a denial as an alert', () => {
    showBlock({ type: 'notice', tone: 'denied', title: 'You cannot see payroll', text: 'Missing permission: payroll.read.' })
    const alert = screen.getByRole('alert')
    expect(alert).toHaveAttribute('data-tone', 'denied')
    expect(alert).toHaveTextContent('Missing permission: payroll.read.')
  })

  it('marks a simulated result with the badge and its own look', () => {
    showBlock({ type: 'notice', tone: 'simulated', title: 'Synchronised with the SAP simulator', text: 'Four fixture records were loaded.' })
    const note = screen.getByRole('note')
    expect(note.className).toContain('sim-hatch')
    expect(within(note).getByText('Simulated')).toBeInTheDocument()
  })

  it('plain information is a note with an optional link', () => {
    showBlock({ type: 'notice', tone: 'info', title: 'Draft saved', link: '/procurement/requisitions' })
    expect(screen.getByRole('note')).toHaveTextContent('Draft saved')
    expect(screen.getByRole('link', { name: /Open in Procurement/ })).toBeInTheDocument()
  })
})

describe('approval status block', () => {
  const approval: ApprovalStatusBlock = {
    type: 'approval_status',
    request_id: 'apr_00053',
    number: 'APR-2026-0053',
    status: 'pending',
    title: 'Purchase order PO-2026-0070',
    amount: 12900,
    policy_rule: 'Purchase orders from EUR 5,000 to 25,000: Procurement Manager',
    waiting_for: ['Luca Ferraro'],
    waiting_for_role: 'Procurement Manager',
    steps: [{ position: 1, role_name: 'Procurement Manager', approvers: ['Luca Ferraro'], status: 'pending' }],
    link: '/approvals?request=apr_00053',
  }

  it('says who it is waiting for and that nothing has taken effect', () => {
    showBlock(approval)
    expect(screen.getByText('Awaiting approval')).toBeInTheDocument()
    expect(screen.getByText(/Waiting for Luca Ferraro \(Procurement Manager\)\. It has not taken effect yet\./)).toBeInTheDocument()
    expect(screen.getByText(/Purchase orders from EUR 5,000 to 25,000/)).toBeInTheDocument()
    expect(screen.getByText('Can decide: Luca Ferraro')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open in Approvals/ })).toHaveAttribute('href', '/approvals?request=apr_00053')
  })

  it('shows the live status of the request instead of the stored snapshot', () => {
    const live: ApprovalStatusBlock = { ...approval, status: 'approved', waiting_for: [], steps: [{ position: 1, role_name: 'Procurement Manager', status: 'approved', decided_by_name: 'Luca Ferraro', decided_at: '2026-12-10T09:30:00Z', comment: 'Within budget.' }] }
    showBlock(approval, { liveApproval: live })
    expect(screen.queryByText(/It has not taken effect yet/)).not.toBeInTheDocument()
    expect(screen.getByText(/Approved by Luca Ferraro/)).toBeInTheDocument()
    expect(screen.getByText(/Within budget\./)).toBeInTheDocument()
  })

  it('says when the policy approved automatically', () => {
    showBlock({ ...approval, status: 'approved', auto_approved: true, waiting_for: [], steps: [] })
    expect(screen.getByText('Approved automatically')).toBeInTheDocument()
    expect(screen.getByText(/the policy approved this automatically/)).toBeInTheDocument()
  })
})

describe('question block', () => {
  const question: ResultBlock = {
    type: 'question',
    prompt: 'Which supplier should the order go to?',
    field: 'supplier_id',
    options: [
      { label: 'Vertex IT Distribution B.V.', value: 'sup_vertex', description: 'Preferred supplier' },
      { label: 'Lumen Workspace Ltd', value: 'sup_lumen' },
    ],
  }

  it('sends the chosen option back with the run and the field', () => {
    const onAnswer = vi.fn()
    showBlock(question, { runId: 'run_5', runStatus: 'needs_input', onAnswer, interactive: true })
    fireEvent.click(screen.getByRole('button', { name: /Vertex IT Distribution/ }))
    expect(onAnswer).toHaveBeenCalledWith('Vertex IT Distribution B.V.', { run_id: 'run_5', field: 'supplier_id', value: 'sup_vertex', label: 'Vertex IT Distribution B.V.' })
  })

  it('cannot be answered once the run has moved on', () => {
    const onAnswer = vi.fn()
    showBlock(question, { runId: 'run_5', runStatus: 'completed', onAnswer, interactive: true })
    expect(screen.getByRole('button', { name: /Lumen Workspace/ })).toBeDisabled()
    expect(screen.getByText('This question has been answered or is no longer open.')).toBeInTheDocument()
  })
})

describe('confirmation card', () => {
  const soon = new Date(Date.now() + 10 * 60_000).toISOString()
  const preview: ActionPreviewBlock = {
    type: 'action_preview',
    title: 'Create purchase order',
    summary: '10 x Business laptop 14-inch from Vertex IT Distribution B.V.',
    tool: 'procurement.create_purchase_order',
    risk: 'high',
    fields: [
      { label: 'Supplier', value: 'Vertex IT Distribution B.V.' },
      { label: 'Total', value: 12900, format: 'currency' },
    ],
    lines: { type: 'table', columns: [{ key: 'description', label: 'Item' }, { key: 'quantity', label: 'Qty', type: 'number' }], rows: [{ description: 'Business laptop 14-inch', quantity: 10 }] },
    approval: { required: true, policy_rule: 'Purchase orders from EUR 5,000 to 25,000: Procurement Manager', steps: [{ approver_role: 'procurement_manager', role_name: 'Procurement Manager', approvers: ['Luca Ferraro'] }] },
    warnings: ['The department budget is 82% used.'],
    confirmation: { run_id: 'run_77', token: 'tok_abc', expires_at: soon },
  }

  it('shows exactly what would happen and that nothing has been executed', () => {
    show(<ConfirmationCard block={preview} context={{ runStatus: 'awaiting_confirmation', interactive: true }} />)
    const card = screen.getByTestId('confirmation-card')
    expect(card).toHaveTextContent('Preview: nothing has been executed')
    expect(card).toHaveTextContent('High risk')
    expect(card).toHaveTextContent('10 x Business laptop 14-inch from Vertex IT Distribution B.V.')
    expect(within(card).getByText(/12,900/)).toBeInTheDocument()
    expect(within(card).getByText('Business laptop 14-inch')).toBeInTheDocument()
    expect(card).toHaveTextContent('Required after you confirm')
    expect(card).toHaveTextContent('Purchase orders from EUR 5,000 to 25,000: Procurement Manager')
    expect(card).toHaveTextContent('Can decide: Luca Ferraro')
    expect(card).toHaveTextContent('The department budget is 82% used.')
    expect(card).toHaveTextContent('Bound to exactly these values.')
    expect(screen.queryByTestId('confirmation-resolved')).not.toBeInTheDocument()
  })

  it('confirms with the run and the token from the server, and names the approval in the button', () => {
    const onConfirm = vi.fn()
    const onCancel = vi.fn()
    show(<ConfirmationCard block={preview} context={{ runStatus: 'awaiting_confirmation', interactive: true, onConfirm, onCancel }} />)
    fireEvent.click(screen.getByRole('button', { name: 'Confirm and submit for approval' }))
    expect(onConfirm).toHaveBeenCalledWith('run_77', 'tok_abc')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalledWith('run_77')
  })

  it('offers plain execution when no approval is required', () => {
    show(<ConfirmationCard block={{ ...preview, approval: { required: false } }} context={{ runStatus: 'awaiting_confirmation', interactive: true }} />)
    expect(screen.getByRole('button', { name: 'Confirm and execute' })).toBeEnabled()
    expect(screen.getByTestId('confirmation-card')).toHaveTextContent('Not required')
  })

  it('cannot be confirmed when the policy blocks the action', () => {
    const onConfirm = vi.fn()
    show(<ConfirmationCard block={{ ...preview, approval: { ...preview.approval, blocked: true, note: 'Above the limit of any approver.' } }} context={{ runStatus: 'awaiting_confirmation', interactive: true, onConfirm }} />)
    const button = screen.getByRole('button', { name: 'Confirm and submit for approval' })
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(onConfirm).not.toHaveBeenCalled()
    expect(screen.getByTestId('confirmation-card')).toHaveTextContent('Above the limit of any approver.')
  })

  it('has no confirm button without a server token', () => {
    show(<ConfirmationCard block={{ ...preview, confirmation: null }} context={{ runStatus: 'awaiting_confirmation', interactive: true }} />)
    expect(screen.queryByRole('button', { name: /Confirm/ })).not.toBeInTheDocument()
  })

  it('an expired preview can no longer be confirmed', () => {
    const past = new Date(Date.now() - 60_000).toISOString()
    show(<ConfirmationCard block={{ ...preview, confirmation: { run_id: 'run_77', token: 'tok_abc', expires_at: past } }} context={{ runStatus: 'awaiting_confirmation', interactive: true }} />)
    expect(screen.queryByRole('button', { name: /Confirm/ })).not.toBeInTheDocument()
    expect(screen.getByTestId('confirmation-resolved')).toHaveTextContent('This preview has expired. Nothing was executed')
  })

  it('an older turn can no longer be confirmed', () => {
    show(<ConfirmationCard block={preview} context={{ runStatus: 'awaiting_confirmation', interactive: false }} />)
    expect(screen.queryByRole('button', { name: /Confirm/ })).not.toBeInTheDocument()
    expect(screen.getByTestId('confirmation-resolved')).toHaveTextContent('no longer the latest turn')
  })

  it.each([
    ['cancelled', 'Cancelled. Nothing was executed.'],
    ['denied', 'Denied. Nothing was executed.'],
    ['failed', 'Confirmed, but the action failed.'],
    ['awaiting_approval', 'Confirmed by you and submitted for approval.'],
    ['completed', 'Confirmed by you and executed.'],
  ])('after the run is %s it reads "%s" and offers no buttons', (status, text) => {
    show(<ConfirmationCard block={preview} context={{ runStatus: status, interactive: true }} />)
    expect(screen.getByTestId('confirmation-resolved')).toHaveTextContent(text)
    expect(screen.queryByRole('button', { name: /Confirm|Cancel/ })).not.toBeInTheDocument()
  })

  it('while the run is still streaming it claims nothing and offers no buttons', () => {
    show(<ConfirmationCard block={preview} context={{ runStatus: 'streaming', interactive: false }} />)
    expect(screen.getByTestId('confirmation-resolved')).toHaveTextContent('Preparing the preview. Nothing has been executed.')
    expect(screen.getByTestId('confirmation-card')).not.toHaveTextContent('Confirmed')
    expect(screen.queryByRole('button', { name: /Confirm|Cancel/ })).not.toBeInTheDocument()
  })

  it('shows which button is working and blocks the other', () => {
    show(<ConfirmationCard block={preview} context={{ runStatus: 'awaiting_confirmation', interactive: true, busy: 'confirm:run_77' }} />)
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  })

  it('is what the dispatcher renders for an action preview', () => {
    showBlock(preview, { runStatus: 'awaiting_confirmation', interactive: true })
    expect(screen.getByTestId('confirmation-card')).toBeInTheDocument()
  })
})
