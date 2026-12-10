import { useState } from 'react'
import { Link, Route, Routes, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { api } from '../api/client'
import type { Customer, Deal, Employee, Forecast, Page, Row, SalesPipeline } from '../api/types'
import { date, label as toLabel, money, moneyCompact, number, percent } from '../lib/format'
import { useAgentRecord } from '../state/dock'
import { useOptions } from '../state/session'
import { AskAboutRecord } from '../agent/AgentDock'
import { ChartWithTable } from '../components/charts'
import { DataTable, ResourceTable, type Column, type FilterDef } from '../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined } from '../components/FormDialog'
import { ModulePage, UnknownTab, useModuleTabs } from '../components/Module'
import { ErrorBanner, useWrite } from '../components/Outcome'
import { Drawer, DrawerSection } from '../components/overlays'
import { QueryView } from '../components/states'
import { Button, Card, CardHeader, Facts, Note, PageBody, Select, SimulatedBadge, SourceBadge, Stat, StatusBadge, cx } from '../components/ui'

const OPEN_STAGES = ['lead', 'qualified', 'proposal', 'negotiation']

function usePipeline() {
  return useQuery({ queryKey: ['/api/sales/pipeline'], queryFn: () => api.get<SalesPipeline>('/api/sales/pipeline') })
}

function useCustomerOptions() {
  const query = useQuery({ queryKey: ['/api/sales/customers', 'options'], queryFn: () => api.get<Page<Customer>>('/api/sales/customers', { page_size: 200, sort: 'name' }), staleTime: 60_000 })
  return (query.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))
}

function useSalesPeople() {
  const query = useQuery({ queryKey: ['/api/hr/employees', 'sales'], queryFn: () => api.get<Page<Employee>>('/api/hr/employees', { page_size: 200, department_id: 'dep_sales', sort: 'name' }), staleTime: 5 * 60_000 })
  return (query.data?.items ?? []).map((e) => ({ value: e.id, label: e.name }))
}

/* ---------- forms ---------- */

function DealForm({ customerId, onClose }: { customerId?: string; onClose: () => void }) {
  const options = useOptions()
  const customers = useCustomerOptions()
  const owners = useSalesPeople()
  const write = useWrite<Record<string, string>, Deal>(
    (v) => api.post<Deal>('/api/sales/deals', { customer_id: v.customer_id, title: v.title, value: numberOrUndefined(v.value) ?? 0, stage: v.stage || 'lead', expected_close: textOrUndefined(v.expected_close), owner_id: textOrUndefined(v.owner_id), notes: textOrUndefined(v.notes) }),
    { success: (d) => `Deal "${d.title}" created`, successBody: (d) => `${d.customer}, ${money(d.value)}, stage ${toLabel(d.stage).toLowerCase()} (${number(d.probability)}% probability).`, onSuccess: onClose },
  )
  return (
    <FormDialog
      title="New deal"
      fields={[
        { name: 'customer_id', label: 'Customer', type: 'select', required: true, options: customers },
        { name: 'title', label: 'Title', required: true },
        { name: 'value', label: 'Value (EUR)', type: 'number', required: true, min: 0 },
        { name: 'stage', label: 'Stage', type: 'select', options: options.dealStages.filter((s) => OPEN_STAGES.includes(s.value)), placeholder: 'Lead' },
        { name: 'expected_close', label: 'Expected close', type: 'date' },
        { name: 'owner_id', label: 'Owner', type: 'select', options: owners, placeholder: 'Me' },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]}
      initial={{ customer_id: customerId ?? '' }}
      submitLabel="Create deal"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function CustomerForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const owners = useSalesPeople()
  const write = useWrite<Record<string, string>, Customer>(
    (v) => api.post<Customer>('/api/sales/customers', { name: v.name, country: textOrUndefined(v.country), city: textOrUndefined(v.city), industry: textOrUndefined(v.industry), segment: textOrUndefined(v.segment), account_manager_id: textOrUndefined(v.account_manager_id), payment_terms_days: numberOrUndefined(v.payment_terms_days), notes: textOrUndefined(v.notes) }),
    {
      success: (c) => `Customer ${c.name} added`,
      onSuccess: (c) => {
        onClose()
        navigate(`/sales/customers/${c.id}`)
      },
    },
  )
  return (
    <FormDialog
      title="Add customer"
      fields={[
        { name: 'name', label: 'Name', required: true, wide: true },
        { name: 'industry', label: 'Industry' },
        { name: 'segment', label: 'Segment', placeholder: 'e.g. Enterprise' },
        { name: 'country', label: 'Country code', placeholder: 'e.g. DE' },
        { name: 'city', label: 'City' },
        { name: 'account_manager_id', label: 'Account manager', type: 'select', options: owners, placeholder: 'Me' },
        { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: 0 },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]}
      submitLabel="Add customer"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

/* ---------- pipeline board ---------- */

function PipelineTab() {
  const options = useOptions()
  const pipeline = usePipeline()
  const deals = useQuery({ queryKey: ['/api/sales/deals', 'board'], queryFn: () => api.get<Page<Deal>>('/api/sales/deals', { open_only: true, page_size: 500, sort: 'value', order: 'desc' }) })
  const forecast = useQuery({ queryKey: ['/api/sales/forecast'], queryFn: () => api.get<Forecast>('/api/sales/forecast', { months: 6 }) })
  const [adding, setAdding] = useState(false)
  const [dragging, setDragging] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const move = useWrite<{ id: string; stage: string }, Deal>(({ id, stage }) => api.post<Deal>(`/api/sales/deals/${id}/move`, { stage }), {
    success: (d) => `"${d.title}" moved to ${toLabel(d.stage).toLowerCase()}`,
    successBody: (d) => (d.stage === 'won' || d.stage === 'lost' ? `The deal is closed as ${d.stage}.` : `Probability is now ${number(d.probability)}%.`),
  })
  const canManage = Boolean(pipeline.data?.can_manage)
  if (pipeline.isError) {
    return (
      <PageBody>
        <QueryView query={pipeline}>{() => null}</QueryView>
      </PageBody>
    )
  }
  return (
    <PageBody>
      <QueryView query={pipeline} rows={3}>
        {(p) => (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Open pipeline" value={money(p.open_value)} detail={`${p.open_deals} open deals`} to="/sales/deals?open_only=true" />
            <Stat label="Weighted pipeline" value={money(p.weighted_value)} detail="Value × stage probability" />
            <Stat label="Won, last 12 months" value={money(p.won_value_12_months)} detail={`${p.won_12_months} deals`} to="/sales/deals?stage=won" />
            <Stat label="Win rate" value={p.win_rate_pct === null || p.win_rate_pct === undefined ? '–' : percent(p.win_rate_pct)} detail="Of deals closed in the last 12 months" />
          </div>
        )}
      </QueryView>
      <Card pad={false}>
        <CardHeader
          className="p-4 pb-3"
          title="Pipeline board"
          hint={canManage ? 'Drag a deal to another stage, or use the menu on its card. Won and lost close the deal.' : 'Only the Sales department can move deals.'}
          actions={
            canManage ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                New deal
              </Button>
            ) : null
          }
        />
        {move.error ? <ErrorBanner error={move.error} className="mx-4 mb-3" /> : null}
        <QueryView query={deals}>
          {(page) => (
            <div className="scroll-thin grid auto-cols-[minmax(250px,1fr)] grid-flow-col gap-3 overflow-x-auto px-4 pb-4" data-testid="pipeline-board">
              {OPEN_STAGES.map((stage) => {
                const list = page.items.filter((d) => d.stage === stage)
                const summary = ((pipeline.data?.stages ?? []) as Row[]).find((s) => s.stage === stage)
                return (
                  <section
                    key={stage}
                    aria-label={toLabel(stage)}
                    data-stage={stage}
                    onDragOver={(e) => {
                      if (!canManage || !dragging) return
                      e.preventDefault()
                      setOver(stage)
                    }}
                    onDragLeave={() => setOver((o) => (o === stage ? null : o))}
                    onDrop={(e) => {
                      e.preventDefault()
                      setOver(null)
                      const deal = page.items.find((d) => d.id === dragging)
                      if (deal && deal.stage !== stage) move.mutate({ id: deal.id, stage })
                      setDragging(null)
                    }}
                    className={cx('flex min-h-[10rem] flex-col rounded-lg border bg-bg/70', over === stage ? 'border-accent bg-accent-soft/40' : 'border-line')}
                  >
                    <header className="border-b border-line px-3 py-2">
                      <div className="flex items-center justify-between">
                        <StatusBadge status={stage} />
                        <span className="nums text-xs text-fg-3">{list.length} {list.length === 1 ? 'deal' : 'deals'}</span>
                      </div>
                      {summary ? (
                        <div className="nums mt-1 text-xs text-fg-2">
                          {moneyCompact(summary.value)} <span className="text-fg-3">· {number(summary.probability)}% probability</span>
                        </div>
                      ) : null}
                    </header>
                    <ul className="scroll-thin max-h-[32rem] flex-1 space-y-2 overflow-y-auto p-2">
                      {list.length === 0 ? <li className="px-1 py-3 text-center text-xs text-fg-3">No deal in this stage</li> : null}
                      {list.map((deal) => (
                        <li
                          key={deal.id}
                          draggable={canManage}
                          onDragStart={() => setDragging(deal.id)}
                          onDragEnd={() => setDragging(null)}
                          className={cx('rounded-md border border-line bg-panel p-2.5 shadow-card', canManage && 'cursor-grab active:cursor-grabbing', dragging === deal.id && 'opacity-50')}
                          data-testid="deal-card"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="text-sm font-medium leading-snug text-fg">{deal.title}</div>
                            {deal.simulated ? <SimulatedBadge /> : null}
                          </div>
                          <Link to={`/sales/customers/${deal.customer_id}`} className="text-xs text-accent-text hover:underline">
                            {deal.customer}
                          </Link>
                          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-x-2 text-xs text-fg-2">
                            <span className="nums font-semibold text-fg">{money(deal.value)}</span>
                            <span>{deal.expected_close ? `Close ${date(deal.expected_close)}` : 'No close date'}</span>
                          </div>
                          <div className="mt-0.5 text-xs text-fg-3">{deal.owner ?? 'No owner'}</div>
                          {canManage ? (
                            <Select
                              aria-label={`Move ${deal.title}`}
                              className="mt-2 h-7 text-xs"
                              value=""
                              disabled={move.isPending && move.variables?.id === deal.id}
                              onChange={(e) => {
                                if (e.target.value) move.mutate({ id: deal.id, stage: e.target.value })
                              }}
                              options={options.dealStages.filter((s) => s.value !== deal.stage).map((s) => ({ value: s.value, label: `Move to ${s.label.toLowerCase()}` }))}
                              placeholder="Move to…"
                            />
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </section>
                )
              })}
            </div>
          )}
        </QueryView>
      </Card>
      <Card>
        <CardHeader title="Forecast" hint={forecast.data?.note} />
        <QueryView query={forecast} rows={4}>
          {(f) => (
            <div className="mt-3">
              <ChartWithTable
                kind="bar"
                data={f.months as Row[]}
                xKey="label"
                xLabel="Expected close"
                series={[
                  { key: 'value', label: 'Deal value', format: 'currency' },
                  { key: 'weighted_value', label: 'Weighted value', format: 'currency' },
                ]}
                height={220}
                footer={<>Weighted total for the period: <span className="nums font-medium text-fg">{money(f.weighted_total)}</span></>}
              />
            </div>
          )}
        </QueryView>
      </Card>
      {adding ? <DealForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- customers ---------- */

function CustomerDrawer({ id, onClose, canManage }: { id: string; onClose: () => void; canManage: boolean }) {
  const query = useQuery({ queryKey: ['/api/sales/customers', id], queryFn: () => api.get<Customer>(`/api/sales/customers/${id}`) })
  const customer = query.data
  const [adding, setAdding] = useState(false)
  useAgentRecord(customer ? { record_type: 'customer', record_id: customer.id, label: customer.name } : null)
  return (
    <Drawer
      title={customer?.name ?? 'Customer'}
      subtitle={customer ? [customer.industry, customer.segment, [customer.city, customer.country].filter(Boolean).join(', ')].filter(Boolean).join(' · ') : undefined}
      badge={customer ? <span className="flex gap-1"><StatusBadge status={customer.status} /><SourceBadge row={customer} /></span> : null}
      onClose={onClose}
      width={680}
      footer={
        customer ? (
          <>
            <AskAboutRecord />
            {canManage ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                New deal
              </Button>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(c) => (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Revenue, all time" value={moneyCompact(c.revenue_total)} detail={c.revenue_12_months !== null && c.revenue_12_months !== undefined ? `${moneyCompact(c.revenue_12_months)} in 12 months` : undefined} />
              <Stat label="Open deals" value={number(c.open_deals)} />
              <Stat label="Outstanding" value={money(c.outstanding)} detail={`${c.open_invoices} open invoices`} />
              <Stat label="Overdue" value={money(c.overdue)} tone={c.overdue ? 'danger' : undefined} detail={c.oldest_days_overdue ? `Oldest ${c.oldest_days_overdue} days` : undefined} />
            </div>
            <Facts columns={3} items={[{ label: 'Account manager', value: c.account_manager ?? '–' }, { label: 'Segment', value: c.segment ?? '–' }, { label: 'Industry', value: c.industry ?? '–' }]} />
            <DrawerSection title="Deals">
              {(c.deals ?? []).length === 0 ? (
                <p className="text-sm text-fg-3">No deal with this customer yet.</p>
              ) : (
                <DataTable<Row>
                  dense
                  rows={c.deals as Row[]}
                  rowKey={(r) => String(r.id)}
                  columns={[
                    { key: 'title', header: 'Deal', render: (r) => <span className="block min-w-[10rem] font-medium text-fg">{String(r.title)}</span> },
                    { key: 'stage', header: 'Stage', format: 'status' },
                    { key: 'value', header: 'Value', format: 'currency' },
                    { key: 'expected_close', header: 'Close', format: 'date', hideOnMobile: true },
                    { key: 'owner', header: 'Owner', hideOnMobile: true },
                  ]}
                />
              )}
            </DrawerSection>
            <DrawerSection title="Open invoices">
              {c.open_invoice_list === null || c.open_invoice_list === undefined ? (
                <p className="text-sm text-fg-3">Invoice details are restricted for your role.</p>
              ) : c.open_invoice_list.length === 0 ? (
                <p className="text-sm text-fg-3">Nothing is outstanding.</p>
              ) : (
                <DataTable<Row>
                  dense
                  rows={c.open_invoice_list as Row[]}
                  rowKey={(r) => String(r.id)}
                  columns={[
                    { key: 'number', header: 'Invoice', render: (r) => <Link className="font-medium text-accent-text hover:underline" to={`/finance/invoices/${r.id}`}>{String(r.number)}</Link> },
                    { key: 'due_date', header: 'Due', format: 'date' },
                    { key: 'balance', header: 'Open balance', format: 'currency' },
                    { key: 'status', header: 'Status', render: (r) => <span className="flex items-center gap-1"><StatusBadge status={String(r.status)} />{r.days_overdue ? <span className="nums text-xs text-danger">{String(r.days_overdue)} days</span> : null}</span> },
                  ]}
                />
              )}
            </DrawerSection>
          </>
        )}
      </QueryView>
      {adding && customer ? <DealForm customerId={customer.id} onClose={() => setAdding(false)} /> : null}
    </Drawer>
  )
}

function CustomersTab() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const pipeline = usePipeline()
  const canManage = Boolean(pipeline.data?.can_manage)
  const [adding, setAdding] = useState(false)
  const columns: Column<Customer>[] = [
    { key: 'name', header: 'Customer', sortable: true, render: (r) => <span className="flex min-w-[10rem] flex-wrap items-center gap-1.5"><span className="font-medium text-fg">{r.name}</span><SourceBadge row={r} /></span> },
    { key: 'industry', header: 'Industry', sortable: true, hideOnMobile: true },
    { key: 'country', header: 'Country', sortable: true, hideOnMobile: true },
    { key: 'account_manager', header: 'Account manager', hideOnMobile: true },
    { key: 'revenue_total', header: 'Revenue', sortable: true, sortKey: 'revenue', format: 'currency' },
    { key: 'open_deals', header: 'Open deals', format: 'number', hideOnMobile: true },
    { key: 'outstanding', header: 'Outstanding', format: 'currency' },
    { key: 'overdue', header: 'Overdue', align: 'right', render: (r) => (r.overdue ? <span className="font-medium text-danger">{money(r.overdue)}</span> : <span className="text-fg-3">{money(0)}</span>) },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Customer>
          path="/api/sales/customers"
          columns={columns}
          rowKey={(r) => r.id}
          filters={[{ key: 'q', label: 'Search', type: 'search', placeholder: 'Name, industry or city' }]}
          defaultSort={{ key: 'revenue', order: 'desc' }}
          exportPath="/api/sales/customers/export"
          onRowClick={(r) => navigate({ pathname: `/sales/customers/${r.id}`, search: params.toString() })}
          selectedKey={id}
          toolbar={
            canManage ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Add customer
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <CustomerDrawer key={id} id={id} canManage={canManage} onClose={() => navigate({ pathname: '/sales/customers', search: params.toString() })} /> : null}
      {adding ? <CustomerForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- deals ---------- */

function DealsTab() {
  const options = useOptions()
  const pipeline = usePipeline()
  const canManage = Boolean(pipeline.data?.can_manage)
  const [adding, setAdding] = useState(false)
  const move = useWrite<{ id: string; stage: string }, Deal>(({ id, stage }) => api.post<Deal>(`/api/sales/deals/${id}/move`, { stage }), { success: (d) => `"${d.title}" moved to ${toLabel(d.stage).toLowerCase()}` })
  const columns: Column<Deal>[] = [
    { key: 'title', header: 'Deal', render: (r) => <span className="block min-w-[12rem] font-medium text-fg">{r.title}{r.simulated ? <span className="ml-1.5"><SimulatedBadge /></span> : null}</span> },
    { key: 'customer', header: 'Customer', sortable: true, render: (r) => <Link className="text-accent-text hover:underline" to={`/sales/customers/${r.customer_id}`}>{r.customer}</Link> },
    { key: 'owner', header: 'Owner', hideOnMobile: true },
    { key: 'value', header: 'Value', sortable: true, format: 'currency' },
    { key: 'probability', header: 'Probability', align: 'right', hideOnMobile: true, render: (r) => `${number(r.probability)}%` },
    { key: 'weighted_value', header: 'Weighted', format: 'currency', hideOnMobile: true },
    { key: 'expected_close', header: 'Expected close', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.expected_close)}</span> },
    {
      key: 'stage',
      header: 'Stage',
      sortable: true,
      render: (r) =>
        canManage && OPEN_STAGES.includes(r.stage) ? (
          <Select aria-label={`Stage of ${r.title}`} className="h-7 w-auto text-xs" value={r.stage} disabled={move.isPending && move.variables?.id === r.id} onChange={(e) => move.mutate({ id: r.id, stage: e.target.value })} options={options.dealStages} />
        ) : (
          <StatusBadge status={r.stage} />
        ),
    },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Deal or customer' },
    { key: 'stage', label: 'Stage', type: 'select', options: options.dealStages },
    { key: 'open_only', label: 'Open only', type: 'toggle' },
  ]
  return (
    <PageBody>
      {move.error ? <ErrorBanner error={move.error} /> : null}
      <Card pad={false}>
        <ResourceTable<Deal>
          path="/api/sales/deals"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={['customer_id', 'owner_id']}
          defaultSort={{ key: 'expected_close', order: 'asc' }}
          exportPath="/api/sales/deals/export"
          toolbar={
            canManage ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                New deal
              </Button>
            ) : null
          }
        />
      </Card>
      {!canManage && pipeline.data ? <Note tone="info">You can read customers and deals. Changing them is reserved for the Sales department&apos;s manager.</Note> : null}
      {adding ? <DealForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

export default function SalesPage() {
  const { tabs } = useModuleTabs([
    { to: '/sales', label: 'Pipeline', end: true },
    { to: '/sales/customers', label: 'Customers' },
    { to: '/sales/deals', label: 'Deals' },
  ])
  return (
    <ModulePage title="Sales & CRM" description="Customers, the deal pipeline and the weighted forecast." module="sales" tabs={tabs}>
      <Routes>
        <Route index element={<PipelineTab />} />
        <Route path="customers" element={<CustomersTab />} />
        <Route path="customers/:id" element={<CustomersTab />} />
        <Route path="deals" element={<DealsTab />} />
        <Route path="*" element={<UnknownTab to="/sales" label="Sales & CRM" />} />
      </Routes>
    </ModulePage>
  )
}
