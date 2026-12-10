import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Ban, CreditCard, Pencil, Plus, Send } from 'lucide-react'
import { api } from '../../api/client'
import type { ActionOutcome, Ageing, Customer, Expense, Invoice, Page, Row, Supplier } from '../../api/types'
import { date, label as toLabel, money } from '../../lib/format'
import { useAgentRecord } from '../../state/dock'
import { useOptions, useSession } from '../../state/session'
import { AskAboutRecord } from '../../agent/AgentDock'
import { SegmentBar } from '../../components/charts'
import { DataTable, ResourceTable, type Column, type FilterDef } from '../../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined, type FieldSpec } from '../../components/FormDialog'
import { ApprovalSummary, ErrorBanner, OutcomeBanner, useWrite } from '../../components/Outcome'
import { Drawer, DrawerSection } from '../../components/overlays'
import { QueryView } from '../../components/states'
import { Button, Card, CardHeader, Facts, Note, PageBody, SourceBadge, StatusBadge } from '../../components/ui'

/* ---------- invoices ---------- */

const invoiceColumns: Column<Invoice>[] = [
  { key: 'number', header: 'Number', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
  { key: 'type', header: 'Type', render: (r) => (r.type === 'AR' ? 'Receivable' : 'Payable'), hideOnMobile: true },
  { key: 'counterparty', header: 'Counterparty', sortable: true, render: (r) => <span className="block min-w-[9rem]">{r.counterparty}</span> },
  { key: 'issue_date', header: 'Issued', format: 'date', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.issue_date)}</span> },
  { key: 'due_date', header: 'Due', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.due_date)}</span> },
  { key: 'total', header: 'Total', format: 'currency', sortable: true, total: true },
  { key: 'balance', header: 'Open balance', format: 'currency', sortable: true, total: true },
  {
    key: 'status',
    header: 'Status',
    render: (r) => (
      <span className="flex flex-wrap items-center gap-1">
        <StatusBadge status={r.status} />
        {r.status === 'overdue' && r.days_overdue ? <span className="nums whitespace-nowrap text-xs text-danger">{r.days_overdue} days</span> : null}
        <SourceBadge row={r} />
      </span>
    ),
  },
]

function useCounterparties() {
  const { can } = useSession()
  const customers = useQuery({
    queryKey: ['/api/sales/customers', 'options'],
    queryFn: () => api.get<Page<Customer>>('/api/sales/customers', { page_size: 200 }),
    enabled: can('sales.read', 'sales.manage'),
    staleTime: 60_000,
  })
  const suppliers = useQuery({
    queryKey: ['/api/procurement/suppliers', 'options'],
    queryFn: () => api.get<Page<Supplier>>('/api/procurement/suppliers', { page_size: 200 }),
    enabled: can('procurement.read'),
    staleTime: 60_000,
  })
  return {
    customers: (customers.data?.items ?? []).map((c) => ({ value: c.id, label: c.name })),
    suppliers: (suppliers.data?.items ?? []).map((s) => ({ value: s.id, label: s.name })),
  }
}

function InvoiceForm({ invoice, onClose }: { invoice?: Invoice; onClose: () => void }) {
  const options = useOptions()
  const parties = useCounterparties()
  const navigate = useNavigate()
  const editing = Boolean(invoice)
  const write = useWrite<Record<string, string>, Invoice>(
    (v) => {
      const lines = [{ description: v.description || 'Invoice line', quantity: numberOrUndefined(v.quantity) ?? 1, unit_price: numberOrUndefined(v.unit_price) ?? 0 }]
      if (invoice) {
        return api.patch<Invoice>(`/api/finance/invoices/${invoice.id}`, {
          description: textOrUndefined(v.description),
          category: textOrUndefined(v.category),
          department_id: textOrUndefined(v.department_id),
          number: textOrUndefined(v.number),
          issue_date: textOrUndefined(v.issue_date),
          due_date: textOrUndefined(v.due_date),
          lines,
        })
      }
      return api.post<Invoice>('/api/finance/invoices', {
        type: v.type,
        customer_id: v.type === 'AR' ? textOrUndefined(v.customer_id) : undefined,
        supplier_id: v.type === 'AP' ? textOrUndefined(v.supplier_id) : undefined,
        number: v.type === 'AP' ? textOrUndefined(v.number) : undefined,
        issue_date: textOrUndefined(v.issue_date),
        due_date: textOrUndefined(v.due_date),
        category: textOrUndefined(v.category),
        department_id: textOrUndefined(v.department_id),
        description: textOrUndefined(v.description),
        lines,
        status: v.status || 'draft',
      })
    },
    {
      success: (inv) => (editing ? `Invoice ${inv.number} updated` : `Invoice ${inv.number} created`),
      successBody: (inv) => `${inv.counterparty}, ${money(inv.total)} including VAT. Status: ${toLabel(inv.status).toLowerCase()}.`,
      onSuccess: (inv) => {
        onClose()
        navigate(`/finance/invoices/${inv.id}`)
      },
    },
  )
  const firstLine = invoice?.lines?.[0]
  const fields: FieldSpec[] = [
    ...(editing
      ? []
      : ([
          {
            name: 'type',
            label: 'Type',
            type: 'select',
            required: true,
            options: [
              { value: 'AR', label: 'Customer invoice (receivable)' },
              { value: 'AP', label: 'Supplier invoice (payable)' },
            ],
          },
          { name: 'customer_id', label: 'Customer', type: 'select', required: true, options: parties.customers, when: (v) => v.type === 'AR' },
          { name: 'supplier_id', label: 'Supplier', type: 'select', required: true, options: parties.suppliers, when: (v) => v.type === 'AP' },
        ] as FieldSpec[])),
    { name: 'number', label: "Supplier's invoice number", placeholder: 'As printed on the invoice', when: (v) => editing || v.type === 'AP' },
    { name: 'description', label: 'Description', required: true, wide: true },
    { name: 'quantity', label: 'Quantity', type: 'number', min: 0 },
    { name: 'unit_price', label: 'Unit price, net (EUR)', type: 'number', required: true, min: 0 },
    { name: 'issue_date', label: 'Issue date', type: 'date' },
    { name: 'due_date', label: 'Due date', type: 'date', hint: 'Leave empty to use the payment terms.' },
    { name: 'category', label: 'Category', type: 'select', options: [...options.revenueCategories, ...options.expenseCategories], placeholder: 'Default' },
    { name: 'department_id', label: 'Department', type: 'select', options: options.departments, placeholder: 'Default' },
    ...(editing
      ? []
      : ([
          {
            name: 'status',
            label: 'Save as',
            type: 'select',
            options: [
              { value: 'draft', label: 'Draft (not in the ledger)' },
              { value: 'sent', label: 'Posted (enters the ledger)' },
            ],
            placeholder: 'Draft (not in the ledger)',
          },
        ] as FieldSpec[])),
  ]
  return (
    <FormDialog
      title={editing ? `Edit draft ${invoice?.number}` : 'Add invoice'}
      description={editing ? 'Only drafts can be edited. Posted invoices are changed by voiding and re-issuing.' : 'VAT is computed by the server at the company rate.'}
      fields={fields}
      initial={
        invoice
          ? {
              number: invoice.number,
              description: firstLine?.description ?? invoice.description ?? '',
              quantity: String(firstLine?.quantity ?? 1),
              unit_price: String(firstLine?.unit_price ?? invoice.net),
              issue_date: invoice.issue_date,
              due_date: invoice.due_date,
              category: invoice.category ?? '',
              department_id: invoice.department_id ?? '',
            }
          : { type: 'AR', quantity: '1' }
      }
      submitLabel={editing ? 'Save changes' : 'Add invoice'}
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function PaymentForm({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const write = useWrite<Record<string, string>, ActionOutcome>(
    (v) => api.post<ActionOutcome>(`/api/finance/invoices/${invoice.id}/payments`, { amount: numberOrUndefined(v.amount), date: textOrUndefined(v.date), method: v.method || 'bank_transfer', reference: textOrUndefined(v.reference) }),
    { silent: true },
  )
  return (
    <FormDialog
      title={`Record a payment for ${invoice.number}`}
      description={`${invoice.counterparty}. Open balance ${money(invoice.balance)}.`}
      fields={[
        { name: 'amount', label: 'Amount (EUR)', type: 'number', required: true, min: 0 },
        { name: 'date', label: 'Payment date', type: 'date' },
        {
          name: 'method',
          label: 'Method',
          type: 'select',
          options: [
            { value: 'bank_transfer', label: 'Bank transfer' },
            { value: 'direct_debit', label: 'Direct debit' },
            { value: 'card', label: 'Card' },
            { value: 'other', label: 'Other' },
          ],
          placeholder: 'Bank transfer',
        },
        { name: 'reference', label: 'Reference' },
      ]}
      initial={{ amount: String(invoice.balance ?? '') }}
      submitLabel="Record payment"
      note={
        <>
          <strong className="font-semibold text-fg">Internal record only: no bank transfer is executed.</strong> {invoice.type === 'AP' ? 'A supplier payment goes to the approval chain first and is recorded only after approval.' : 'A customer payment is recorded at once.'}
        </>
      }
      busy={write.isPending}
      error={write.error}
      outcome={write.outcome}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function VoidForm({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const write = useWrite<Record<string, string>, Invoice>((v) => api.post<Invoice>(`/api/finance/invoices/${invoice.id}/void`, { reason: textOrUndefined(v.reason) }), {
    success: (inv) => `Invoice ${inv.number} voided`,
    onSuccess: onClose,
  })
  return (
    <FormDialog
      title={`Void ${invoice.number}`}
      description="Only an invoice without payments can be voided. Its ledger entries are reversed."
      fields={[{ name: 'reason', label: 'Reason', type: 'textarea', required: true }]}
      submitLabel="Void invoice"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
      width={460}
    />
  )
}

function InvoiceDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can } = useSession()
  const query = useQuery({ queryKey: ['/api/finance/invoices', id], queryFn: () => api.get<Invoice>(`/api/finance/invoices/${id}`) })
  const invoice = query.data
  const [dialog, setDialog] = useState<'pay' | 'void' | 'edit' | null>(null)
  useAgentRecord(invoice ? { record_type: 'invoice', record_id: invoice.id, label: invoice.number } : null)
  const send = useWrite<void, Invoice>(() => api.post<Invoice>(`/api/finance/invoices/${id}/send`), {
    success: (inv) => `Invoice ${inv.number} posted`,
    successBody: (inv) => (inv.type === 'AR' ? 'It is recorded as sent and has entered the ledger. Nothing was emailed to the customer.' : 'It is recorded and has entered the ledger.'),
  })
  const manage = can('finance.manage')
  const open = invoice && !['paid', 'void', 'draft'].includes(invoice.base_status ?? invoice.status)
  return (
    <Drawer
      title={invoice ? `Invoice ${invoice.number}` : 'Invoice'}
      subtitle={invoice ? `${invoice.type === 'AR' ? 'Receivable from' : 'Payable to'} ${invoice.counterparty}` : undefined}
      badge={invoice ? <span className="flex gap-1"><StatusBadge status={invoice.status} /><SourceBadge row={invoice} /></span> : null}
      onClose={onClose}
      width={640}
      footer={
        invoice ? (
          <>
            <AskAboutRecord />
            {manage && invoice.base_status === 'draft' ? (
              <>
                <Button icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setDialog('edit')}>
                  Edit draft
                </Button>
                <Button variant="primary" icon={<Send className="h-3.5 w-3.5" />} loading={send.isPending} onClick={() => send.mutate()}>
                  Post invoice
                </Button>
              </>
            ) : null}
            {manage && open ? (
              <>
                {(invoice.paid_amount ?? 0) === 0 ? (
                  <Button variant="danger" icon={<Ban className="h-3.5 w-3.5" />} onClick={() => setDialog('void')}>
                    Void
                  </Button>
                ) : null}
                <Button variant="primary" icon={<CreditCard className="h-3.5 w-3.5" />} onClick={() => setDialog('pay')}>
                  Record payment
                </Button>
              </>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(inv) => (
          <>
            {send.error ? <ErrorBanner error={send.error} /> : null}
            <Facts
              columns={3}
              items={[
                { label: 'Issued', value: date(inv.issue_date) },
                { label: 'Due', value: <span className={inv.status === 'overdue' ? 'text-danger' : ''}>{date(inv.due_date)}{inv.days_overdue ? ` (${inv.days_overdue} days overdue)` : ''}</span> },
                { label: 'Payment terms', value: inv.payment_terms ?? '–' },
                { label: 'Net', value: <span className="nums">{money(inv.net)}</span> },
                { label: 'VAT', value: <span className="nums">{money(inv.vat)}</span> },
                { label: 'Total', value: <span className="nums font-semibold">{money(inv.total)}</span> },
                { label: 'Paid', value: <span className="nums">{money(inv.paid_amount)}</span> },
                { label: 'Open balance', value: <span className="nums font-semibold">{money(inv.balance)}</span> },
                { label: 'Department', value: inv.department ?? '–' },
                { label: 'Category', value: toLabel(inv.category) },
                { label: 'Purchase order', value: inv.po_number ? <Link className="text-accent-text hover:underline" to={`/procurement/purchase-orders/${inv.po_id}`}>{inv.po_number}</Link> : 'Not linked' },
                { label: 'Stored status', value: toLabel(inv.base_status) },
              ]}
            />
            <DrawerSection title="Lines">
              <DataTable<Row>
                dense
                rows={(inv.lines ?? []) as Row[]}
                rowKey={(r) => String(r.id ?? r.description)}
                columns={[
                  { key: 'description', header: 'Description' },
                  { key: 'quantity', header: 'Quantity', format: 'number' },
                  { key: 'unit_price', header: 'Unit price', format: 'currency' },
                  { key: 'amount', header: 'Amount', format: 'currency' },
                ]}
              />
            </DrawerSection>
            <DrawerSection title="Payments">
              {(inv.payments ?? []).length === 0 ? (
                <p className="text-sm text-fg-3">No payment has been recorded.</p>
              ) : (
                <DataTable<Row>
                  dense
                  rows={(inv.payments ?? []) as Row[]}
                  rowKey={(r) => String(r.id)}
                  columns={[
                    { key: 'date', header: 'Date', format: 'date' },
                    { key: 'amount', header: 'Amount', format: 'currency' },
                    { key: 'method', header: 'Method', render: (r) => toLabel(r.method) },
                    { key: 'reference', header: 'Reference' },
                  ]}
                />
              )}
              {(inv.pending_payment_requests ?? []).map((request) => (
                <Note key={String(request.id)} tone="warn" className="mt-2">
                  A payment of <span className="nums font-medium">{money(request.amount)}</span> is waiting for approval:{' '}
                  <Link className="font-medium text-accent-text hover:underline" to={`/approvals?request=${request.id}`}>
                    {String(request.number)}
                  </Link>
                  . It is not recorded until it is approved.
                </Note>
              ))}
              {inv.payment_note ? <p className="mt-2 text-xs text-fg-3">{inv.payment_note}</p> : null}
            </DrawerSection>
          </>
        )}
      </QueryView>
      {dialog === 'pay' && invoice ? <PaymentForm invoice={invoice} onClose={() => setDialog(null)} /> : null}
      {dialog === 'void' && invoice ? <VoidForm invoice={invoice} onClose={() => setDialog(null)} /> : null}
      {dialog === 'edit' && invoice ? <InvoiceForm invoice={invoice} onClose={() => setDialog(null)} /> : null}
    </Drawer>
  )
}

const INVOICE_PASSTHROUGH = ['due_from', 'due_to', 'date_from', 'date_to', 'customer_id', 'supplier_id', 'source', 'po_linked']

function useInvoiceFilters(withType: boolean): FilterDef[] {
  const options = useOptions()
  return [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number or counterparty' },
    ...(withType
      ? ([
          {
            key: 'type',
            label: 'Type',
            type: 'select',
            options: [
              { value: 'AR', label: 'Receivable' },
              { value: 'AP', label: 'Payable' },
            ],
          },
        ] as FilterDef[])
      : []),
    { key: 'status', label: 'Status', type: 'select', options: options.invoiceStatuses },
    { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
    { key: 'period', label: 'Issued in', type: 'select', options: options.periods, placeholder: 'Issued: any time' },
  ]
}

export function InvoicesTab() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { can } = useSession()
  const [adding, setAdding] = useState(false)
  const filters = useInvoiceFilters(true)
  const back = () => navigate({ pathname: '/finance/invoices', search: params.toString() })
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Invoice>
          path="/api/finance/invoices"
          columns={invoiceColumns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={INVOICE_PASSTHROUGH}
          defaultSort={{ key: 'issue_date', order: 'desc' }}
          exportPath="/api/finance/invoices/export"
          onRowClick={(r) => navigate({ pathname: `/finance/invoices/${r.id}`, search: params.toString() })}
          selectedKey={id}
          toolbar={
            can('finance.manage') ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Add invoice
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <InvoiceDrawer id={id} onClose={back} /> : null}
      {adding ? <InvoiceForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- payables and receivables ---------- */

export function AgeingTab({ type }: { type: 'AR' | 'AP' }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [selected, setSelected] = useState<string | null>(null)
  const ageing = useQuery({ queryKey: ['/api/finance/ageing', type], queryFn: () => api.get<Ageing>('/api/finance/ageing', { type }) })
  const filters = useInvoiceFilters(false)
  const base = type === 'AR' ? '/finance/receivables' : '/finance/payables'
  return (
    <PageBody>
      <Card>
        <CardHeader title={type === 'AR' ? 'Receivables ageing' : 'Payables ageing'} hint={type === 'AR' ? 'What customers owe, by how long it is past due.' : 'What is owed to suppliers, by how long it is past due.'} />
        <div className="mt-3">
          <QueryView query={ageing} compact>
            {(data) => (
              <div className="grid gap-5 xl:grid-cols-2">
                <div>
                  <div className="mb-3 flex flex-wrap items-baseline gap-x-5 gap-y-1">
                    <div>
                      <span className="nums text-xl font-semibold text-fg">{money(data.total_outstanding)}</span> <span className="text-xs text-fg-3">outstanding in {data.invoice_count} invoices</span>
                    </div>
                    <div>
                      <span className="nums text-base font-semibold text-danger">{money(data.total_overdue)}</span> <span className="text-xs text-fg-3">overdue in {data.overdue_count}</span>
                    </div>
                  </div>
                  <SegmentBar segments={data.buckets.map((b) => ({ key: b.key, label: b.label, value: b.amount, detail: `${b.count} ${b.count === 1 ? 'invoice' : 'invoices'}` }))} />
                </div>
                <div className="min-w-0">
                  <div className="mb-1 text-xs font-medium text-fg-3">By {type === 'AR' ? 'customer' : 'supplier'}</div>
                  <div className="scroll-thin max-h-[220px] overflow-y-auto rounded-md border border-line">
                    <DataTable<Row>
                      dense
                      rows={data.by_counterparty as Row[]}
                      rowKey={(r) => String(r.counterparty)}
                      onRowClick={(r) => {
                        const key = type === 'AR' ? 'customer_id' : 'supplier_id'
                        const next = new URLSearchParams(params)
                        next.set(key, String(r[key]))
                        navigate({ pathname: base, search: next.toString() })
                      }}
                      columns={[
                        { key: 'counterparty', header: type === 'AR' ? 'Customer' : 'Supplier' },
                        { key: 'invoices', header: 'Invoices', format: 'number', hideOnMobile: true },
                        { key: 'outstanding', header: 'Outstanding', format: 'currency' },
                        { key: 'overdue', header: 'Overdue', render: (r) => <span className={r.overdue > 0 ? 'text-danger' : 'text-fg-3'}>{money(r.overdue)}</span>, align: 'right' },
                        { key: 'oldest_days_overdue', header: 'Oldest', render: (r) => (r.oldest_days_overdue ? `${r.oldest_days_overdue} days` : '–'), align: 'right', hideOnMobile: true },
                      ]}
                    />
                  </div>
                </div>
              </div>
            )}
          </QueryView>
        </div>
      </Card>
      <Card pad={false}>
        <ResourceTable<Invoice>
          path="/api/finance/invoices"
          columns={invoiceColumns.filter((c) => c.key !== 'type')}
          rowKey={(r) => r.id}
          filters={filters}
          fixed={{ type, status: 'outstanding' }}
          passthrough={INVOICE_PASSTHROUGH}
          defaultSort={{ key: 'due_date', order: 'asc' }}
          exportPath="/api/finance/invoices/export"
          onRowClick={(r) => setSelected(r.id)}
          selectedKey={selected}
          summary={() => 'Open invoices unless another status is chosen.'}
        />
      </Card>
      {selected ? <InvoiceDrawer id={selected} onClose={() => setSelected(null)} /> : null}
    </PageBody>
  )
}

/* ---------- expenses ---------- */

const expenseColumns: Column<Expense>[] = [
  { key: 'number', header: 'Number', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium">{r.number}</span> },
  { key: 'date', header: 'Date', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.date)}</span> },
  { key: 'employee', header: 'Employee', hideOnMobile: true },
  { key: 'department', header: 'Department', hideOnMobile: true },
  { key: 'category', header: 'Category', render: (r) => toLabel(r.category), hideOnMobile: true },
  { key: 'description', header: 'Description', render: (r) => <span className="block min-w-[10rem]">{r.description}</span> },
  { key: 'amount', header: 'Amount', format: 'currency', sortable: true, total: true },
  { key: 'status', header: 'Status', render: (r) => <span className="flex flex-wrap gap-1"><StatusBadge status={r.status} /><SourceBadge row={r} /></span> },
]

function ExpenseForm({ onClose }: { onClose: () => void }) {
  const options = useOptions()
  const write = useWrite<Record<string, string>, ActionOutcome>(
    (v) => api.post<ActionOutcome>('/api/finance/expenses', { amount: numberOrUndefined(v.amount), category: v.category || 'other', description: v.description, merchant: textOrUndefined(v.merchant), date: textOrUndefined(v.date) }),
    { silent: true },
  )
  return (
    <FormDialog
      title="Record an expense"
      description="The expense is submitted as yours. The approval policy decides whether it needs an approver."
      fields={[
        { name: 'amount', label: 'Amount (EUR)', type: 'number', required: true, min: 0 },
        { name: 'date', label: 'Date', type: 'date', hint: 'Default: today' },
        { name: 'category', label: 'Category', type: 'select', required: true, options: options.expenseCategories },
        { name: 'merchant', label: 'Merchant' },
        { name: 'description', label: 'What it was for', required: true, wide: true },
      ]}
      submitLabel="Record and submit"
      busy={write.isPending}
      error={write.error}
      outcome={write.outcome}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function ExpenseDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can } = useSession()
  const query = useQuery({ queryKey: ['/api/finance/expenses', id], queryFn: () => api.get<Expense>(`/api/finance/expenses/${id}`) })
  const expense = query.data
  useAgentRecord(expense ? { record_type: 'expense', record_id: expense.id, label: expense.number } : null)
  const reimburse = useWrite<void, Expense>(() => api.post<Expense>(`/api/finance/expenses/${id}/reimburse`), {
    success: (e) => `Expense ${e.number} marked as reimbursed`,
    successBody: () => 'Internal record only: no bank transfer is executed.',
  })
  return (
    <Drawer
      title={expense ? `Expense ${expense.number}` : 'Expense'}
      subtitle={expense ? `${expense.employee ?? ''}${expense.department ? `, ${expense.department}` : ''}` : undefined}
      badge={expense ? <span className="flex gap-1"><StatusBadge status={expense.status} /><SourceBadge row={expense} /></span> : null}
      onClose={onClose}
      footer={
        expense ? (
          <>
            <AskAboutRecord />
            {can('finance.manage') && expense.status === 'approved' ? (
              <Button variant="primary" loading={reimburse.isPending} onClick={() => reimburse.mutate()} title="Internal record only: no bank transfer is executed">
                Mark as reimbursed
              </Button>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(e) => (
          <>
            {reimburse.error ? <ErrorBanner error={reimburse.error} /> : null}
            <Facts
              items={[
                { label: 'Amount', value: <span className="nums font-semibold">{money(e.amount)}</span> },
                { label: 'Date', value: date(e.date) },
                { label: 'Category', value: toLabel(e.category) },
                { label: 'Merchant', value: e.merchant ?? '–' },
                { label: 'Description', value: e.description },
                { label: 'Recorded through', value: toLabel(e.source ?? 'manual') },
              ]}
            />
            <DrawerSection title="Approval">
              {e.approval ? <ApprovalSummary approval={e.approval} /> : <p className="text-sm text-fg-2">{e.status === 'approved' || e.status === 'reimbursed' ? 'Approved without a request on record (within the automatic limit, or seeded history).' : 'No approval request is attached.'}</p>}
            </DrawerSection>
            {e.status === 'approved' ? <Note tone="info">Marking an expense as reimbursed is an internal record only: no bank transfer is executed.</Note> : null}
          </>
        )}
      </QueryView>
    </Drawer>
  )
}

export function ExpensesTab() {
  const options = useOptions()
  const { can } = useSession()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const selected = params.get('expense')
  const select = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('expense', id)
    else next.delete('expense')
    setParams(next, { replace: true })
  }
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number or description' },
    { key: 'status', label: 'Status', type: 'select', options: options.expenseStatuses },
    { key: 'category', label: 'Category', type: 'select', options: options.expenseCategories },
    { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
    { key: 'period', label: 'Period', type: 'select', options: options.periods, placeholder: 'Period: any time' },
    { key: 'mine', label: 'Only mine', type: 'toggle' },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Expense>
          path="/api/finance/expenses"
          columns={expenseColumns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={['employee_id', 'date_from', 'date_to']}
          defaultSort={{ key: 'date', order: 'desc' }}
          exportPath="/api/finance/expenses/export"
          onRowClick={(r) => select(r.id)}
          selectedKey={selected}
          summary={(page) => (page.scope_label ?? page.scope ? `Showing ${page.scope_label ?? page.scope}.` : can('finance.read') ? 'Showing all expenses.' : can('finance.dept.read') ? 'Showing the expenses of your department.' : 'Showing your own expenses.')}
          toolbar={
            can('expenses.submit') ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Record expense
              </Button>
            ) : null
          }
        />
      </Card>
      {selected ? <ExpenseDrawer id={selected} onClose={() => select(null)} /> : null}
      {adding ? <ExpenseForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

export { OutcomeBanner }
