import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { apiError, page, renderPage, stubFetch } from '../test/harness'
import FinancePage from './finance/FinancePage'
import HrPage from './hr/HrPage'
import ProcurementPage, { ComparisonPanel } from './procurement/ProcurementPage'
import ApprovalsPage from './ApprovalsPage'
import AuditPage from './AuditPage'

afterEach(() => vi.unstubAllGlobals())

const pendingApproval = {
  id: 'apr_00060',
  number: 'APR-2026-0060',
  request_type: 'purchase_order',
  type_label: 'Purchase order',
  subject_type: 'purchase_order',
  subject_id: 'po_00070',
  title: 'PO-2026-0070 Business laptops',
  requester_id: 'emp_stefan_novak',
  requester_name: 'Stefan Novak',
  department: 'Procurement',
  amount: 12900,
  status: 'pending',
  policy_rule: 'Purchase order, above EUR 5,000 up to EUR 25,000: Procurement Manager',
  auto_approved: false,
  payload: null,
  channel: 'ui',
  submitted_at: '2026-12-10T09:00:00Z',
  decided_at: null,
  steps: [{ id: 'aps_1', position: 1, approver_role: 'procurement_manager', role_name: 'Procurement Manager', status: 'pending', approvers: ['Luca Ferraro'], decided_by_name: null, decided_at: null, comment: null }],
  waiting_for: ['Luca Ferraro'],
  waiting_for_role: 'Procurement Manager',
  can_decide: true,
  can_withdraw: false,
}

/* ---------- Finance ---------- */

describe('Finance: record an expense', () => {
  const expense = { id: 'exp_1', number: 'EXP-2026-0449', employee: 'Test User', department: 'Finance', date: '2026-12-09', category: 'travel', merchant: 'Trenitalia', description: 'Train to Milan', amount: 86.5, status: 'approved', source: 'seed' }

  function open(reply: () => unknown) {
    const backend = stubFetch([
      { path: '/api/finance/expenses', reply: page([expense], { totals: { amount: 86.5 }, scope_label: 'your own expenses' }) },
      { method: 'POST', path: '/api/finance/expenses', reply },
    ])
    renderPage(<FinancePage />, { route: '/finance/expenses', path: '/finance/*', permissions: ['expenses.submit'] })
    return backend
  }

  async function fillAndSubmit() {
    fireEvent.click(await screen.findByRole('button', { name: 'Record expense' }))
    const dialog = await screen.findByRole('dialog', { name: 'Record an expense' })
    fireEvent.change(within(dialog).getByLabelText(/Amount \(EUR\)/), { target: { value: '640' } })
    fireEvent.change(within(dialog).getByLabelText(/Category/), { target: { value: 'software' } })
    fireEvent.change(within(dialog).getByLabelText(/What it was for/), { target: { value: 'Design tool licence' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Record and submit' }))
    return dialog
  }

  it('lists what the API returns and locks the tabs the role cannot use', async () => {
    open(() => ({}))
    expect(await screen.findByText('EXP-2026-0449')).toBeInTheDocument()
    expect(screen.getByText('Train to Milan')).toBeInTheDocument()
    expect(screen.getByText(/Showing your own expenses\./)).toBeInTheDocument()
    // The ledger needs finance.read, which this role does not hold.
    expect(screen.queryByRole('link', { name: 'Ledger' })).not.toBeInTheDocument()
    expect(screen.getByText('Ledger').closest('[title]')).toHaveAttribute('title', expect.stringContaining('finance.read'))
  })

  it('shows what the backend really did: submitted for approval, not done', async () => {
    const backend = open(() => ({
      outcome: 'submitted_for_approval',
      message: 'Expense EXP-2026-0450 was recorded and waits for approval.',
      record_type: 'expense',
      record: { ...expense, id: 'exp_2', number: 'EXP-2026-0450', status: 'submitted' },
      approval: { ...pendingApproval, id: 'apr_00061', number: 'APR-2026-0061', waiting_for: ['Sofia Ricci'], waiting_for_role: 'Finance Manager', policy_rule: 'Expense, above EUR 500: Finance Manager' },
    }))
    await fillAndSubmit()
    const banner = await screen.findByTestId('outcome-banner')
    expect(banner).toHaveAttribute('data-outcome', 'submitted_for_approval')
    expect(banner).toHaveTextContent('Expense EXP-2026-0450 was recorded and waits for approval.')
    expect(banner).toHaveTextContent('Waiting for: Sofia Ricci (Finance Manager)')
    expect(banner).toHaveTextContent('Expense, above EUR 500: Finance Manager')
    expect(backend.of('POST', '/api/finance/expenses')[0].body).toEqual({ amount: 640, category: 'software', description: 'Design tool licence' })
  })

  it('reports an automatic approval as such', async () => {
    open(() => ({ outcome: 'auto_approved', message: 'Expense EXP-2026-0450 is below the threshold and was approved by policy.', record_type: 'expense', record: expense, approval: null }))
    await fillAndSubmit()
    expect(await screen.findByTestId('outcome-banner')).toHaveAttribute('data-outcome', 'auto_approved')
  })

  it('keeps the form open and says nothing was changed when the backend refuses', async () => {
    open(() => apiError(422, 'validation_error', 'The amount exceeds the single-expense limit.'))
    const dialog = await fillAndSubmit()
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The amount exceeds the single-expense limit.')
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Nothing was changed.')
    expect(screen.queryByTestId('outcome-banner')).not.toBeInTheDocument()
  })

  it('does not post while a required field is empty', async () => {
    const backend = open(() => ({}))
    fireEvent.click(await screen.findByRole('button', { name: 'Record expense' }))
    const dialog = await screen.findByRole('dialog', { name: 'Record an expense' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Record and submit' }))
    expect(within(dialog).getByText('Amount (EUR) is required')).toBeInTheDocument()
    expect(backend.of('POST', '/api/finance/expenses')).toHaveLength(0)
  })

  it('renders the no-access state when the list itself is refused', async () => {
    stubFetch([{ path: '/api/finance/expenses', reply: () => apiError(403, 'permission_denied', 'You are not allowed to see expenses.', { permission: 'expenses.submit' }) }])
    renderPage(<FinancePage />, { route: '/finance/expenses', path: '/finance/*', permissions: ['expenses.submit'] })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("You don't have access to this")
    expect(alert).toHaveTextContent('Missing permission: expenses.submit')
  })
})

/* ---------- HR ---------- */

describe('HR: request leave', () => {
  it('submits the request and shows who has to approve it', async () => {
    const leave = { id: 'lv_1', number: 'LV-2026-0101', employee: 'Test User', department: 'Finance', leave_type: 'annual', start_date: '2026-12-22', end_date: '2026-12-24', days: 3, status: 'approved', source: 'seed' }
    const backend = stubFetch([
      { path: '/api/hr/leave', reply: page([leave], { scope: 'your own requests' }) },
      { path: '/api/hr/leave/on-leave', reply: { date: '2026-12-10', count: 0, scope: 'your department', items: [] } },
      { path: '/api/hr/leave/balance', reply: { employee: 'Test User', year: 2026, entitled: 26, carried_over: 2, used: 14, pending: 0, remaining: 14 } },
      {
        method: 'POST',
        path: '/api/hr/leave',
        reply: {
          outcome: 'submitted_for_approval',
          message: 'Leave request LV-2026-0102 (2 days) was submitted.',
          record_type: 'leave_request',
          record: { ...leave, id: 'lv_2', number: 'LV-2026-0102', status: 'pending' },
          approval: { ...pendingApproval, id: 'apr_00062', number: 'APR-2026-0062', waiting_for: ['Sofia Ricci'], waiting_for_role: 'Department Manager', policy_rule: 'Leave: the department manager' },
        },
      },
    ])
    renderPage(<HrPage />, { route: '/hr/leave', path: '/hr/*', permissions: ['hr.self', 'directory.read'] })

    expect(await screen.findByText('LV-2026-0101')).toBeInTheDocument()
    expect(await screen.findByText('14')).toBeInTheDocument()
    expect(screen.getByText('Nobody within your scope is on leave today.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Request leave' }))
    const dialog = await screen.findByRole('dialog', { name: 'Request leave' })
    fireEvent.change(within(dialog).getByLabelText(/First day/), { target: { value: '2027-01-07' } })
    fireEvent.change(within(dialog).getByLabelText(/Last day/), { target: { value: '2027-01-08' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Submit request' }))

    const banner = await screen.findByTestId('outcome-banner')
    expect(banner).toHaveAttribute('data-outcome', 'submitted_for_approval')
    expect(banner).toHaveTextContent('Waiting for: Sofia Ricci (Department Manager)')
    expect(backend.of('POST', '/api/hr/leave')[0].body).toEqual({ start_date: '2027-01-07', end_date: '2027-01-08', leave_type: 'annual' })
  })
})

/* ---------- Procurement ---------- */

describe('Procurement: submit a purchase order', () => {
  const draft = {
    id: 'po_00070',
    number: 'PO-2026-0070',
    title: 'Business laptops',
    supplier: 'Vertex IT Distribution B.V.',
    supplier_id: 'sup_vertex',
    department: 'Procurement',
    created_by: 'emp_stefan_novak',
    created_by_name: 'Stefan Novak',
    order_date: '2026-12-10',
    expected_date: '2026-12-18',
    payment_terms: '30 days',
    net: 10573.77,
    vat: 2326.23,
    total: 12900,
    status: 'draft',
    lines: [{ id: 'pol_1', description: 'Business laptop 14-inch', quantity: 10, unit_price: 1057.38, total: 10573.77, received_quantity: 0 }],
    approval: null,
    deliveries: [],
    source: 'ui',
  }

  it('sends the order to approval and shows the chain; the UI does not approve anything itself', async () => {
    let submitted = false
    const backend = stubFetch([
      { path: '/api/procurement/purchase-orders', reply: () => page([submitted ? { ...draft, status: 'pending_approval' } : draft], { totals: { net: draft.net, total: draft.total } }) },
      { path: '/api/procurement/purchase-orders/po_00070', reply: () => (submitted ? { ...draft, status: 'pending_approval', approval: pendingApproval } : draft) },
      {
        method: 'POST',
        path: '/api/procurement/purchase-orders/po_00070/submit',
        reply: () => {
          submitted = true
          return { outcome: 'submitted_for_approval', message: 'Purchase order PO-2026-0070 was submitted for approval.', record_type: 'purchase_order', record: { ...draft, status: 'pending_approval' }, approval: pendingApproval }
        },
      },
    ])
    renderPage(<ProcurementPage />, { route: '/procurement/purchase-orders/po_00070', path: '/procurement/*', permissions: ['procurement.read', 'procurement.po.prepare'], user: { employee_id: 'emp_stefan_novak', name: 'Stefan Novak' } })

    const submit = await screen.findByTestId('po-submit')
    expect(screen.getByText(/Not submitted yet\. The approval route is decided by the policy/)).toBeInTheDocument()
    // Issuing needs procurement.manage: a preparer never sees it.
    expect(screen.queryByRole('button', { name: 'Mark as issued' })).not.toBeInTheDocument()

    fireEvent.click(submit)
    const banner = await screen.findByTestId('outcome-banner')
    expect(banner).toHaveAttribute('data-outcome', 'submitted_for_approval')
    expect(banner).toHaveTextContent('Waiting for: Luca Ferraro (Procurement Manager)')
    expect(backend.of('POST', /\/submit$/)).toHaveLength(1)
    // After the refetch the drawer shows the pending chain and no longer offers to submit.
    await waitFor(() => expect(screen.queryByTestId('po-submit')).not.toBeInTheDocument())
    expect(screen.getByText('Can decide: Luca Ferraro')).toBeInTheDocument()
    expect(backend.calls.some((c) => /approve|decide/.test(c.path))).toBe(false)
  })

  it('shows a denial from the backend and leaves the order a draft', async () => {
    stubFetch([
      { path: '/api/procurement/purchase-orders', reply: page([draft]) },
      { path: '/api/procurement/purchase-orders/po_00070', reply: draft },
      { method: 'POST', path: '/api/procurement/purchase-orders/po_00070/submit', reply: () => apiError(403, 'permission_denied', 'You are not allowed to prepare purchase orders.', { permission: 'procurement.po.prepare' }) },
    ])
    renderPage(<ProcurementPage />, { route: '/procurement/purchase-orders/po_00070', path: '/procurement/*', permissions: ['procurement.read', 'procurement.po.prepare'], user: { employee_id: 'emp_stefan_novak' } })
    fireEvent.click(await screen.findByTestId('po-submit'))
    const alert = await screen.findByTestId('error-banner')
    expect(alert).toHaveTextContent('Denied')
    expect(alert).toHaveTextContent('Missing permission: procurement.po.prepare')
    expect(screen.queryByTestId('outcome-banner')).not.toBeInTheDocument()
    expect(screen.getByTestId('po-submit')).toBeInTheDocument()
  })
})

describe('Procurement: supplier comparison with editable weights', () => {
  const comparison = (weights: Record<string, number>, winner: 'vertex' | 'lumen') => ({
    title: 'Supplier comparison: 27-inch monitor',
    criteria: [
      { key: 'price', label: 'Price', direction: 'lower', format: 'currency' },
      { key: 'delivery', label: 'Delivery time', direction: 'lower', format: 'days' },
    ],
    weights,
    items: [
      { id: 'quo_22', number: 'QUO-2026-0022', name: 'Vertex IT Distribution B.V.', values: { price: 219, delivery: 6 }, scores: { price: 48, delivery: 100 }, total_score: winner === 'vertex' ? 74 : 53.2, rank: winner === 'vertex' ? 1 : 2, recommended: winner === 'vertex' },
      { id: 'quo_23', number: 'QUO-2026-0023', name: 'Lumen Workspace Ltd', values: { price: 205, delivery: 12 }, scores: { price: 100, delivery: 0 }, total_score: winner === 'lumen' ? 90 : 50, rank: winner === 'lumen' ? 1 : 2, recommended: winner === 'lumen' },
    ],
    recommendation: winner === 'vertex' ? { number: 'QUO-2026-0022', name: 'Vertex IT Distribution B.V.', total_score: 74, reasons: ['Best on delivery time.'] } : { number: 'QUO-2026-0023', name: 'Lumen Workspace Ltd', total_score: 90, reasons: ['Lowest price.'] },
    price_basis: 'unit price, net',
  })

  it('asks the server to score again with the entered weights and shows its new ranking', async () => {
    const backend = stubFetch([
      {
        method: 'POST',
        path: '/api/procurement/quotations/compare',
        reply: (call) => {
          const weights = (call.body as { weights?: Record<string, number> }).weights
          return weights ? comparison(weights, 'lumen') : comparison({ price: 50, delivery: 50 }, 'vertex')
        },
      },
    ])
    renderPage(<ComparisonPanel itemId="itm_monitor" />, { route: '/procurement/quotations', path: '/procurement/quotations', permissions: ['procurement.read'] })

    expect(await screen.findByText(/Recommended: Vertex IT Distribution B\.V\./)).toBeInTheDocument()
    expect(backend.of('POST', '/api/procurement/quotations/compare')[0].body).toEqual({ item_id: 'itm_monitor' })
    const recalculate = screen.getByRole('button', { name: 'Recalculate' })
    expect(recalculate).toBeDisabled()

    fireEvent.change(screen.getByLabelText('Price weight'), { target: { value: '90' } })
    fireEvent.change(screen.getByLabelText('Delivery time weight'), { target: { value: '10' } })
    // Editing the weights changes nothing until the server has scored again.
    expect(screen.getByText(/Recommended: Vertex IT Distribution B\.V\./)).toBeInTheDocument()
    fireEvent.click(recalculate)

    expect(await screen.findByText(/Recommended: Lumen Workspace Ltd/)).toBeInTheDocument()
    expect(backend.of('POST', '/api/procurement/quotations/compare')[1].body).toEqual({ item_id: 'itm_monitor', weights: { price: 90, delivery: 10 } })
    // Read access alone does not offer to create an order.
    expect(screen.queryByText('Create a purchase order from:')).not.toBeInTheDocument()
  })
})

/* ---------- Approvals ---------- */

describe('Approval Center: decide a request', () => {
  function open() {
    let current: Record<string, unknown> = pendingApproval
    const backend = stubFetch([
      { path: '/api/approvals', reply: () => page([current]) },
      { path: '/api/approvals/counts', reply: { to_decide: 1, mine: 0, all: 1 } },
      { path: '/api/approvals/apr_00060', reply: () => current },
      {
        method: 'POST',
        path: '/api/approvals/apr_00060/decide',
        reply: (call) => {
          const body = call.body as { decision: string; comment?: string }
          const status = body.decision === 'approve' ? 'approved' : 'rejected'
          current = { ...pendingApproval, status, can_decide: false, waiting_for: [], decided_at: '2026-12-10T10:00:00Z', steps: [{ ...pendingApproval.steps[0], status, decided_by_name: 'Luca Ferraro', decided_at: '2026-12-10T10:00:00Z', comment: body.comment ?? null }] }
          return current
        },
      },
    ])
    renderPage(<ApprovalsPage />, { route: '/approvals?request=apr_00060', path: '/approvals/*', permissions: ['approvals.decide'], user: { name: 'Luca Ferraro', role: 'procurement_manager' } })
    return backend
  }

  it('approves through the backend and then shows the decided chain', async () => {
    const backend = open()
    const detail = await screen.findByTestId('approval-detail')
    expect(detail).toHaveAttribute('data-status', 'pending')
    expect(detail).toHaveTextContent('Purchase order, above EUR 5,000 up to EUR 25,000: Procurement Manager')
    expect(detail).toHaveTextContent('Waiting for Luca Ferraro (Procurement Manager).')

    fireEvent.click(screen.getByTestId('approval-approve'))
    await waitFor(() => expect(screen.getByTestId('approval-detail')).toHaveAttribute('data-status', 'approved'))
    expect(backend.of('POST', '/api/approvals/apr_00060/decide')[0].body).toEqual({ decision: 'approve' })
    expect(screen.getByText(/Approved by Luca Ferraro/)).toBeInTheDocument()
    expect(screen.queryByTestId('approval-approve')).not.toBeInTheDocument()
  })

  it('a rejection needs a reason before anything is sent', async () => {
    const backend = open()
    fireEvent.click(await screen.findByTestId('approval-reject'))
    expect(await screen.findByText('Give a reason for the rejection.')).toBeInTheDocument()
    expect(backend.of('POST', /\/decide$/)).toHaveLength(0)

    fireEvent.change(screen.getByLabelText('Decision comment'), { target: { value: 'Over the quarterly budget.' } })
    fireEvent.click(screen.getByTestId('approval-reject'))
    await waitFor(() => expect(screen.getByTestId('approval-detail')).toHaveAttribute('data-status', 'rejected'))
    expect(backend.of('POST', /\/decide$/)[0].body).toEqual({ decision: 'reject', comment: 'Over the quarterly budget.' })
  })

  it('offers no decision to someone who is not an approver of the step', async () => {
    stubFetch([
      { path: '/api/approvals', reply: page([pendingApproval]) },
      { path: '/api/approvals/counts', reply: { to_decide: 0, mine: 1, all: 1 } },
      { path: '/api/approvals/apr_00060', reply: { ...pendingApproval, can_decide: false, can_withdraw: true } },
    ])
    renderPage(<ApprovalsPage />, { route: '/approvals?request=apr_00060', path: '/approvals/*', permissions: [] })
    expect(await screen.findByText(/You cannot decide it yourself, but you can withdraw it\./)).toBeInTheDocument()
    expect(screen.queryByTestId('approval-approve')).not.toBeInTheDocument()
    expect(screen.getByTestId('approval-withdraw')).toBeInTheDocument()
  })
})

/* ---------- Audit ---------- */

describe('Audit Logs', () => {
  const entries = [
    { id: 2, seq: 2, timestamp: '2026-12-10T09:05:00Z', user_id: 'usr_tom_becker', user_name: 'Tom Becker', role: 'employee', channel: 'agent', module: 'hr', action: 'hr.payroll_summary', request_text: 'Show me the payroll summary', plan: ['Check the permission payroll.read'], tool: 'hr.payroll_summary', record_label: null, data_accessed: null, result: 'denied', approval_status: null, detail: 'Missing permission payroll.read', hash: 'b'.repeat(64), prev_hash: 'a'.repeat(64) },
    { id: 1, seq: 1, timestamp: '2026-12-10T09:00:00Z', user_id: 'usr_stefan_novak', user_name: 'Stefan Novak', role: 'employee', channel: 'ui', module: 'procurement', action: 'purchase_order.submit', request_text: null, plan: null, tool: null, record_label: 'PO-2026-0070', data_accessed: null, result: 'pending_approval', approval_status: 'pending', detail: 'Submitted for approval.', hash: 'a'.repeat(64), prev_hash: '0'.repeat(64) },
  ]
  const filters = { users: [{ id: 'usr_tom_becker', name: 'Tom Becker' }], modules: ['hr', 'procurement'], results: ['success', 'denied', 'pending_approval'], channels: ['ui', 'agent'] }

  it('lists entries with who, channel and result, and verifies the chain on request', async () => {
    const backend = stubFetch([
      { path: '/api/audit', reply: page(entries) },
      { path: '/api/audit/filters', reply: filters },
      { path: '/api/audit/verify', reply: { ok: true, entries_checked: 303, last_hash: 'f6ee00e5', problem: null } },
    ])
    renderPage(<AuditPage />, { route: '/audit', path: '/audit/*', permissions: ['audit.read_all', 'audit.verify'] })

    const denied = (await screen.findByText('hr.payroll_summary')).closest('tr') as HTMLElement
    expect(within(denied).getByText('Tom Becker')).toBeInTheDocument()
    expect(within(denied).getByText('Denied')).toBeInTheDocument()
    expect(within(denied).getByText('"Show me the payroll summary"')).toBeInTheDocument()
    const submitted = screen.getByText('purchase_order.submit').closest('tr') as HTMLElement
    expect(within(submitted).getByText('PO-2026-0070')).toBeInTheDocument()

    // Verification runs only when asked for.
    expect(backend.of('GET', '/api/audit/verify')).toHaveLength(0)
    fireEvent.click(screen.getByTestId('verify-chain'))
    const result = await screen.findByTestId('verify-result')
    expect(result).toHaveTextContent('The audit chain is intact')
    expect(result).toHaveTextContent('303 entries checked')

    fireEvent.click(denied)
    const detail = await screen.findByTestId('audit-detail')
    expect(within(detail).getByTestId('audit-plan')).toHaveTextContent('Check the permission payroll.read')
    expect(detail).toHaveTextContent('b'.repeat(64))
  })

  it('reports a broken chain as broken', async () => {
    stubFetch([
      { path: '/api/audit', reply: page(entries) },
      { path: '/api/audit/filters', reply: filters },
      { path: '/api/audit/verify', reply: { ok: false, entries_checked: 120, last_hash: null, problem: { seq: 121, reason: 'hash mismatch' } } },
    ])
    renderPage(<AuditPage />, { route: '/audit', path: '/audit/*', permissions: ['audit.read_all', 'audit.verify'] })
    fireEvent.click(await screen.findByTestId('verify-chain'))
    const result = await screen.findByTestId('verify-result')
    expect(result).toHaveTextContent('The audit chain is broken')
    expect(result).toHaveTextContent('hash mismatch')
  })

  it('does not offer verification without the permission', async () => {
    stubFetch([
      { path: '/api/audit', reply: page(entries.slice(1)) },
      { path: '/api/audit/filters', reply: filters },
    ])
    renderPage(<AuditPage />, { route: '/audit', path: '/audit/*', permissions: [] })
    expect(await screen.findByText('purchase_order.submit')).toBeInTheDocument()
    expect(screen.queryByTestId('verify-chain')).not.toBeInTheDocument()
  })
})
