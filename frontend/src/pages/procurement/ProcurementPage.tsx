import { useMemo, useState } from 'react'
import { Link, Route, Routes, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Ban, PackageCheck, Pencil, Plus, Scale, Send, ShoppingCart, Trash2 } from 'lucide-react'
import { api } from '../../api/client'
import type { ActionOutcome, CatalogItem, Comparison, ComparisonBlock, Delivery, Page, ProcurementOverview, PurchaseOrder, Quotation, Requisition, Row, SpendAnalysis, Supplier } from '../../api/types'
import { date, label as toLabel, money, number, percent, signedPercent } from '../../lib/format'
import { useAgentRecord } from '../../state/dock'
import { useOptions, useSession } from '../../state/session'
import { AskAboutRecord } from '../../agent/AgentDock'
import { ComparisonBlockView } from '../../agent/blocks'
import { BarList, ChartWithTable } from '../../components/charts'
import { DataTable, ResourceTable, useClientSort, type Column, type FilterDef } from '../../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined } from '../../components/FormDialog'
import { ModulePage, TabRedirect, UnknownTab, useModuleTabs } from '../../components/Module'
import { ApprovalSummary, ErrorBanner, OutcomeBanner, useWrite } from '../../components/Outcome'
import { ConfirmDialog, Drawer, DrawerSection } from '../../components/overlays'
import { EmptyState, QueryView } from '../../components/states'
import { Badge, Button, Card, CardHeader, Checkbox, Facts, Field, IconButton, Input, Note, PageBody, Select, SourceBadge, Stat, StatusBadge } from '../../components/ui'

const DELIVERY_STATES = [
  { value: 'open', label: 'Open' },
  { value: 'overdue', label: 'Overdue' },
  { value: 'delivered', label: 'Delivered on time' },
  { value: 'delivered_late', label: 'Delivered late' },
]

function useCatalog() {
  return useQuery({ queryKey: ['/api/procurement/catalog'], queryFn: () => api.get<CatalogItem[]>('/api/procurement/catalog'), staleTime: 5 * 60_000 })
}

function useSupplierOptions(enabled = true) {
  const query = useQuery({
    queryKey: ['/api/procurement/suppliers', 'options'],
    queryFn: () => api.get<Page<Supplier>>('/api/procurement/suppliers', { page_size: 200, sort: 'name' }),
    staleTime: 60_000,
    enabled,
  })
  return useMemo(() => (query.data?.items ?? []).map((s) => ({ value: s.id, label: s.name })), [query.data])
}

/* ---------- order lines editor ---------- */

interface DraftLine {
  item_id: string
  description: string
  quantity: string
  unit_price: string
}

const emptyLine = (): DraftLine => ({ item_id: '', description: '', quantity: '1', unit_price: '' })

function toLines(lines: DraftLine[]) {
  return lines
    .filter((l) => l.item_id || l.description.trim())
    .map((l) => ({
      item_id: l.item_id || undefined,
      description: textOrUndefined(l.description),
      quantity: numberOrUndefined(l.quantity) ?? 1,
      unit_price: numberOrUndefined(l.unit_price),
    }))
}

function LinesEditor({ lines, onChange }: { lines: DraftLine[]; onChange: (lines: DraftLine[]) => void }) {
  const catalog = useCatalog().data ?? []
  const set = (index: number, patch: Partial<DraftLine>) => onChange(lines.map((l, i) => (i === index ? { ...l, ...patch } : l)))
  const total = lines.reduce((sum, l) => sum + (numberOrUndefined(l.quantity) ?? 0) * (numberOrUndefined(l.unit_price) ?? catalog.find((c) => c.id === l.item_id)?.typical_price ?? 0), 0)
  return (
    <div className="rounded-md border border-line">
      <div className="border-b border-line bg-bg/70 px-3 py-1.5 text-xs font-medium text-fg-3">Lines</div>
      <div className="space-y-2 p-3">
        {lines.map((line, index) => {
          const item = catalog.find((c) => c.id === line.item_id)
          return (
            <div key={index} className="grid grid-cols-12 items-end gap-2" data-testid="order-line">
              <Field label="Catalogue item" className="col-span-12 sm:col-span-4">
                <Select
                  aria-label={`Line ${index + 1} item`}
                  value={line.item_id}
                  onChange={(e) => set(index, { item_id: e.target.value })}
                  options={catalog.map((c) => ({ value: c.id, label: `${c.name} (${c.sku})` }))}
                  placeholder="Not in the catalogue"
                />
              </Field>
              <Field label="Description" className="col-span-12 sm:col-span-3">
                <Input aria-label={`Line ${index + 1} description`} value={line.description} onChange={(e) => set(index, { description: e.target.value })} placeholder={item ? item.name : 'What is needed'} />
              </Field>
              <Field label="Quantity" className="col-span-4 sm:col-span-2">
                <Input aria-label={`Line ${index + 1} quantity`} type="number" min={0} step="any" value={line.quantity} onChange={(e) => set(index, { quantity: e.target.value })} />
              </Field>
              <Field label="Unit price (EUR)" className="col-span-6 sm:col-span-2">
                <Input aria-label={`Line ${index + 1} unit price`} type="number" min={0} step="any" value={line.unit_price} onChange={(e) => set(index, { unit_price: e.target.value })} placeholder={item ? String(item.typical_price) : ''} />
              </Field>
              <div className="col-span-2 flex justify-end sm:col-span-1">
                <IconButton label={`Remove line ${index + 1}`} disabled={lines.length === 1} onClick={() => onChange(lines.filter((_, i) => i !== index))}>
                  <Trash2 className="h-4 w-4" />
                </IconButton>
              </div>
            </div>
          )
        })}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => onChange([...lines, emptyLine()])}>
            Add line
          </Button>
          <span className="text-xs text-fg-3">
            Estimated net <span className="nums font-medium text-fg">{money(total)}</span>. Empty prices use the catalogue price; the server computes the final amounts.
          </span>
        </div>
      </div>
    </div>
  )
}

/* ---------- overview ---------- */

function Overview() {
  const options = useOptions()
  const [params, setParams] = useSearchParams()
  const period = params.get('period') ?? 'this_quarter'
  const overview = useQuery({ queryKey: ['/api/procurement/overview'], queryFn: () => api.get<ProcurementOverview>('/api/procurement/overview') })
  const spend = useQuery({ queryKey: ['/api/procurement/spend', period], queryFn: () => api.get<SpendAnalysis>('/api/procurement/spend', { period }) })
  const performance = useQuery({ queryKey: ['/api/procurement/suppliers/performance'], queryFn: () => api.get<{ items: Supplier[]; suppliers_without_deliveries: number }>('/api/procurement/suppliers/performance') })
  return (
    <PageBody>
      <QueryView query={overview}>
        {(o) => {
          const d = o as unknown as Row
          return (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Open purchase orders" value={number(d.open_purchase_orders)} detail="Draft, pending, approved or issued" to="/procurement/purchase-orders" />
            <Stat label="Overdue deliveries" value={number(d.overdue_deliveries)} detail="Past the expected date, not received" tone={d.overdue_deliveries ? 'danger' : undefined} to="/procurement/deliveries?state=overdue" />
            <Stat label={`Committed spend, ${d.spend.period.label}`} value={money(d.spend.spend)} detail={d.spend.change_pct === null || d.spend.change_pct === undefined ? undefined : `${signedPercent(d.spend.change_pct)} vs ${d.spend.period.previous_label}`} />
            <Stat label="Suppliers" value={number(d.suppliers)} detail={`${d.contracts_expiring.length} contracts expiring soon`} to="/procurement/suppliers" />
          </div>
          )
        }}
      </QueryView>
      <Card>
        <CardHeader
          title="Spend analysis"
          hint={spend.data?.note}
          actions={
            <Select
              aria-label="Period"
              className="w-auto"
              value={period}
              options={options.periods}
              onChange={(e) => {
                const next = new URLSearchParams(params)
                next.set('period', e.target.value)
                setParams(next, { replace: true })
              }}
            />
          }
        />
        <QueryView query={spend}>
          {(s) => (
            <div className="mt-3 space-y-4">
              <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-sm">
                <span>
                  <span className="nums text-xl font-semibold text-fg">{money(s.spend)}</span> <span className="text-fg-3">in {s.period.label}</span>
                </span>
                <span className="text-fg-2">
                  {s.orders} orders. Previous: <span className="nums">{money(s.previous_spend)}</span>
                  {s.change_pct !== null && s.change_pct !== undefined ? ` (${signedPercent(s.change_pct)})` : ''}
                </span>
              </div>
              <ChartWithTable kind="bar" data={s.monthly as Row[]} xKey="label" xLabel="Month" series={[{ key: 'spend', label: 'Committed spend', format: 'currency' }]} height={220} />
              <div className="grid gap-6 lg:grid-cols-3">
                <div>
                  <h3 className="mb-2 text-xs font-medium text-fg-3">By category</h3>
                  <BarList format="currency" items={(s.by_category as Row[]).map((r) => ({ key: String(r.category), label: toLabel(r.category), value: Number(r.spend), detail: `${r.orders} orders` }))} />
                </div>
                <div>
                  <h3 className="mb-2 text-xs font-medium text-fg-3">By supplier</h3>
                  <BarList format="currency" items={(s.by_supplier as Row[]).map((r) => ({ key: String(r.supplier_id), label: <Link className="hover:underline" to={`/procurement/suppliers/${r.supplier_id}`}>{String(r.supplier)}</Link>, value: Number(r.spend), detail: `${r.orders} orders` }))} />
                </div>
                <div>
                  <h3 className="mb-2 text-xs font-medium text-fg-3">By department</h3>
                  <BarList format="currency" items={(s.by_department as Row[]).map((r) => ({ key: String(r.department), label: String(r.department), value: Number(r.spend), detail: `${r.orders} orders` }))} />
                </div>
              </div>
            </div>
          )}
        </QueryView>
      </Card>
      <div className="grid gap-4 xl:grid-cols-3">
        <Card pad={false} className="xl:col-span-2">
          <CardHeader className="p-4 pb-3" title="Supplier delivery performance" hint={performance.data ? `Suppliers with recorded deliveries, least reliable first. ${performance.data.suppliers_without_deliveries} suppliers have no deliveries yet.` : undefined} />
          <QueryView query={performance}>
            {(p) => (
              <DataTable<Supplier>
                dense
                rows={p.items}
                rowKey={(r) => r.id}
                columns={[
                  { key: 'name', header: 'Supplier', render: (r) => <Link className="font-medium text-accent-text hover:underline" to={`/procurement/suppliers/${r.id}`}>{r.name}</Link> },
                  { key: 'deliveries', header: 'Deliveries', align: 'right', render: (r) => number(r.performance?.deliveries) },
                  { key: 'on_time_rate', header: 'On time', align: 'right', render: (r) => percent(r.performance?.on_time_rate) },
                  { key: 'avg_days_late', header: 'Avg days late', align: 'right', hideOnMobile: true, render: (r) => number(r.performance?.avg_days_late) },
                  { key: 'overdue', header: 'Overdue now', align: 'right', render: (r) => <span className={r.performance?.overdue ? 'font-medium text-danger' : ''}>{number(r.performance?.overdue)}</span> },
                  { key: 'quality_rating', header: 'Quality', align: 'right', hideOnMobile: true, render: (r) => `${number(r.quality_rating)} / 5` },
                ]}
              />
            )}
          </QueryView>
        </Card>
        <Card>
          <CardHeader title="Contracts expiring" hint="Supplier contracts ending in the next 90 days." />
          <QueryView query={overview}>
            {(d) =>
              d.contracts_expiring.length === 0 ? (
                <p className="mt-3 text-sm text-fg-3">No supplier contract ends soon.</p>
              ) : (
                <ul className="mt-3 divide-y divide-line">
                  {(d.contracts_expiring as Row[]).map((c) => (
                    <li key={String(c.id)} className="flex items-center justify-between gap-3 py-2 text-sm">
                      <Link className="min-w-0 truncate font-medium text-accent-text hover:underline" to={`/procurement/suppliers/${c.id}`}>
                        {String(c.name)}
                      </Link>
                      <span className="shrink-0 text-xs text-fg-2">
                        {date(c.contract_end_date)} <Badge tone={Number(c.days_left) <= 45 ? 'warn' : 'neutral'}>{String(c.days_left)} days</Badge>
                      </span>
                    </li>
                  ))}
                </ul>
              )
            }
          </QueryView>
        </Card>
      </div>
    </PageBody>
  )
}

/* ---------- suppliers ---------- */

function SupplierForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const write = useWrite<Record<string, string>, Supplier>(
    (v) =>
      api.post<Supplier>('/api/procurement/suppliers', {
        name: v.name,
        country: textOrUndefined(v.country),
        city: textOrUndefined(v.city),
        category: textOrUndefined(v.category),
        supplies: textOrUndefined(v.supplies),
        payment_terms_days: numberOrUndefined(v.payment_terms_days),
        lead_time_days: numberOrUndefined(v.lead_time_days),
        contact_name: textOrUndefined(v.contact_name),
        contact_email: textOrUndefined(v.contact_email),
        notes: textOrUndefined(v.notes),
      }),
    {
      success: (s) => `Supplier ${s.name} added`,
      onSuccess: (s) => {
        onClose()
        navigate(`/procurement/suppliers/${s.id}`)
      },
    },
  )
  return (
    <FormDialog
      title="Add supplier"
      fields={[
        { name: 'name', label: 'Name', required: true, wide: true },
        { name: 'category', label: 'Category', placeholder: 'e.g. hardware' },
        { name: 'supplies', label: 'Supplies' },
        { name: 'country', label: 'Country code', placeholder: 'e.g. IT' },
        { name: 'city', label: 'City' },
        { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: 0 },
        { name: 'lead_time_days', label: 'Lead time (days)', type: 'number', min: 0 },
        { name: 'contact_name', label: 'Contact' },
        { name: 'contact_email', label: 'Contact email', type: 'email' },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]}
      submitLabel="Add supplier"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function SupplierDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['/api/procurement/suppliers', id], queryFn: () => api.get<Supplier>(`/api/procurement/suppliers/${id}`) })
  const supplier = query.data
  useAgentRecord(supplier ? { record_type: 'supplier', record_id: supplier.id, label: supplier.name } : null)
  return (
    <Drawer
      title={supplier?.name ?? 'Supplier'}
      subtitle={supplier ? [supplier.supplies, [supplier.city, supplier.country].filter(Boolean).join(', ')].filter(Boolean).join(' · ') : undefined}
      badge={supplier ? <span className="flex gap-1">{supplier.preferred ? <Badge tone="info">Preferred</Badge> : null}<SourceBadge row={supplier} /></span> : null}
      onClose={onClose}
      width={680}
      footer={supplier ? <><AskAboutRecord /><Link to={`/procurement/deliveries?supplier_id=${supplier.id}`}><Button>All deliveries</Button></Link></> : null}
    >
      <QueryView query={query}>
        {(s) => {
          const perf = s.performance
          const inv = s.invoices as Row | null
          return (
            <>
              <Facts
                columns={3}
                items={[
                  { label: 'Category', value: toLabel(s.category) },
                  { label: 'Quality rating', value: `${number(s.quality_rating)} / 5` },
                  { label: 'Reliability', value: percent(s.reliability) },
                  { label: 'Payment terms', value: s.payment_terms ?? '–' },
                  { label: 'Lead time', value: s.lead_time_days ? `${s.lead_time_days} days` : '–' },
                  { label: 'Spend, last 12 months', value: s.spend_12_months === null || s.spend_12_months === undefined ? '–' : <span className="nums">{money(s.spend_12_months)}</span> },
                  { label: 'Contract ends', value: s.contract_end_date ? `${date(s.contract_end_date)} (${s.contract_days_left} days)` : 'No contract on file' },
                  { label: 'Contact', value: String(s.contact_name ?? '–') },
                  { label: 'Email', value: String(s.contact_email ?? '–') },
                ]}
              />
              {s.notes ? <Note tone="info">{s.notes}</Note> : null}
              {perf ? (
                <DrawerSection title="Delivery performance">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <Stat label="Deliveries" value={number(perf.deliveries)} />
                    <Stat label="On time" value={percent(perf.on_time_rate)} detail={`${perf.on_time} of ${perf.delivered} delivered`} />
                    <Stat label="Avg days late" value={number(perf.avg_days_late)} />
                    <Stat label="Overdue now" value={number(perf.overdue)} tone={perf.overdue ? 'danger' : undefined} detail={perf.quality_issues ? `${perf.quality_issues} quality issues` : undefined} />
                  </div>
                </DrawerSection>
              ) : null}
              {inv ? (
                <DrawerSection title="Invoices">
                  {inv.visible === false ? (
                    <p className="text-sm text-fg-3">Invoice amounts are restricted for your role.</p>
                  ) : (
                    <Facts
                      columns={3}
                      items={[
                        { label: 'Open invoices', value: number(inv.open_count) },
                        { label: 'Outstanding', value: <span className="nums">{money(inv.outstanding)}</span> },
                        { label: 'Overdue', value: <span className={Number(inv.overdue) > 0 ? 'nums text-danger' : 'nums'}>{money(inv.overdue)}{inv.overdue_count ? ` (${inv.overdue_count})` : ''}</span> },
                      ]}
                    />
                  )}
                </DrawerSection>
              ) : null}
              <DrawerSection title="Open orders">
                {(s.open_orders ?? []).length === 0 ? (
                  <p className="text-sm text-fg-3">No open purchase order.</p>
                ) : (
                  <DataTable<Row>
                    dense
                    rows={s.open_orders as Row[]}
                    rowKey={(r) => String(r.id)}
                    columns={[
                      { key: 'number', header: 'Order', render: (r) => <Link className="font-medium text-accent-text hover:underline" to={`/procurement/purchase-orders/${r.id}`}>{String(r.number)}</Link> },
                      { key: 'title', header: 'Title', hideOnMobile: true },
                      { key: 'expected_date', header: 'Expected', format: 'date' },
                      { key: 'net', header: 'Net', format: 'currency' },
                      { key: 'status', header: 'Status', format: 'status' },
                    ]}
                  />
                )}
              </DrawerSection>
              <DrawerSection title="Recent deliveries">
                {(s.recent_deliveries ?? []).length === 0 ? (
                  <p className="text-sm text-fg-3">No delivery recorded.</p>
                ) : (
                  <DataTable<Row> dense rows={s.recent_deliveries as Row[]} rowKey={(r) => String(r.id)} columns={deliveryColumns.filter((c) => c.key !== 'supplier') as Column<Row>[]} />
                )}
              </DrawerSection>
            </>
          )
        }}
      </QueryView>
    </Drawer>
  )
}

function SuppliersTab() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { can } = useSession()
  const [adding, setAdding] = useState(false)
  const columns: Column<Supplier>[] = [
    { key: 'name', header: 'Supplier', sortable: true, render: (r) => <span className="flex min-w-[10rem] flex-wrap items-center gap-1.5"><span className="font-medium text-fg">{r.name}</span>{r.preferred ? <Badge tone="info">Preferred</Badge> : null}<SourceBadge row={r} /></span> },
    { key: 'category', header: 'Category', sortable: true, render: (r) => toLabel(r.category) },
    { key: 'country', header: 'Country', sortable: true, hideOnMobile: true },
    { key: 'quality_rating', header: 'Quality', sortable: true, sortKey: 'quality', align: 'right', render: (r) => `${number(r.quality_rating)} / 5` },
    { key: 'reliability', header: 'Reliability', sortable: true, align: 'right', render: (r) => percent(r.reliability) },
    { key: 'on_time', header: 'On time', align: 'right', hideOnMobile: true, render: (r) => (r.performance?.deliveries ? percent(r.performance.on_time_rate) : '–') },
    { key: 'overdue', header: 'Overdue', align: 'right', render: (r) => <span className={r.performance?.overdue ? 'font-medium text-danger' : 'text-fg-3'}>{number(r.performance?.overdue ?? 0)}</span> },
    { key: 'payment_terms', header: 'Terms', hideOnMobile: true },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Name or what they supply' },
    { key: 'preferred', label: 'Preferred only', type: 'toggle' },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Supplier>
          path="/api/procurement/suppliers"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={['category']}
          defaultSort={{ key: 'name', order: 'asc' }}
          exportPath="/api/procurement/suppliers/export"
          onRowClick={(r) => navigate({ pathname: `/procurement/suppliers/${r.id}`, search: params.toString() })}
          selectedKey={id}
          toolbar={
            can('procurement.manage') ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Add supplier
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <SupplierDrawer key={id} id={id} onClose={() => navigate({ pathname: '/procurement/suppliers', search: params.toString() })} /> : null}
      {adding ? <SupplierForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- requisitions ---------- */

function RequisitionForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const [lines, setLines] = useState<DraftLine[]>([emptyLine()])
  const write = useWrite<Record<string, string>, Requisition>(
    (v) => api.post<Requisition>('/api/procurement/requisitions', { title: textOrUndefined(v.title), justification: textOrUndefined(v.justification), needed_by: textOrUndefined(v.needed_by), lines: toLines(lines) }),
    {
      success: (r) => `Requisition ${r.number} saved as a draft`,
      successBody: (r) => `${money(r.total)}. Submit it to start the approval.`,
      onSuccess: (r) => {
        onClose()
        navigate(`/procurement/requisitions/${r.id}`)
      },
    },
  )
  return (
    <FormDialog
      title="New purchase requisition"
      description="Saved as a draft. Nothing is ordered until it is submitted and approved under the approval policy."
      width={760}
      fields={[
        { name: 'title', label: 'Title', wide: true, placeholder: 'Leave empty to name it after the first line' },
        { name: 'needed_by', label: 'Needed by', type: 'date' },
        { name: 'justification', label: 'Justification', type: 'textarea' },
      ]}
      submitLabel="Save draft"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    >
      {() => <LinesEditor lines={lines} onChange={setLines} />}
    </FormDialog>
  )
}

function OrderRequisitionDialog({ requisition, onClose }: { requisition: Requisition; onClose: () => void }) {
  const suppliers = useSupplierOptions()
  const write = useWrite<Record<string, string>, ActionOutcome>((v) => api.post<ActionOutcome>(`/api/procurement/requisitions/${requisition.id}/order`, { supplier_id: v.supplier_id, quotation_id: textOrUndefined(v.quotation_id) }), { silent: true })
  return (
    <FormDialog
      title={`Order ${requisition.number}`}
      description="Creates a purchase order from the approved requisition. The order follows the purchase order approval policy."
      fields={[{ name: 'supplier_id', label: 'Supplier', type: 'select', required: true, options: suppliers, wide: true }]}
      submitLabel="Create purchase order"
      busy={write.isPending}
      error={write.error}
      outcome={write.outcome}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function LinesTable({ lines, received }: { lines: Row[] | null | undefined; received?: boolean }) {
  return (
    <DataTable<Row>
      dense
      rows={lines ?? []}
      rowKey={(r) => String(r.id)}
      columns={[
        { key: 'description', header: 'Item', render: (r) => <span>{String(r.description ?? '')}{r.sku ? <span className="ml-1.5 text-xs text-fg-3">{String(r.sku)}</span> : null}</span> },
        { key: 'quantity', header: 'Quantity', format: 'number' },
        ...(received ? [{ key: 'received_quantity', header: 'Received', format: 'number' } as Column<Row>] : []),
        { key: 'unit_price', header: 'Unit price', format: 'currency' },
        { key: 'amount', header: 'Amount', format: 'currency' },
      ]}
    />
  )
}

function RequisitionDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can, session } = useSession()
  const query = useQuery({ queryKey: ['/api/procurement/requisitions', id], queryFn: () => api.get<Requisition>(`/api/procurement/requisitions/${id}`) })
  const req = query.data
  const [dialog, setDialog] = useState<'order' | 'cancel' | null>(null)
  useAgentRecord(req ? { record_type: 'requisition', record_id: req.id, label: req.number } : null)
  const submit = useWrite<void, ActionOutcome>(() => api.post<ActionOutcome>(`/api/procurement/requisitions/${id}/submit`), { silent: true })
  const cancel = useWrite<void, Requisition>(() => api.post<Requisition>(`/api/procurement/requisitions/${id}/cancel`), { success: (r) => `Requisition ${r.number} cancelled`, onSuccess: () => setDialog(null) })
  const mine = req?.requester_id === session.user.employee_id
  return (
    <Drawer
      title={req ? `Requisition ${req.number}` : 'Requisition'}
      subtitle={req ? `${req.title} · requested by ${req.requester}, ${req.department}` : undefined}
      badge={req ? <span className="flex gap-1"><StatusBadge status={req.status} /><SourceBadge row={req} /></span> : null}
      onClose={onClose}
      width={640}
      footer={
        req ? (
          <>
            <AskAboutRecord />
            {['draft', 'pending_approval'].includes(req.status) && (mine || can('procurement.manage')) ? (
              <Button variant="danger" icon={<Ban className="h-3.5 w-3.5" />} onClick={() => setDialog('cancel')}>
                Cancel requisition
              </Button>
            ) : null}
            {req.status === 'draft' && (mine || can('procurement.manage')) ? (
              <Button variant="primary" icon={<Send className="h-3.5 w-3.5" />} loading={submit.isPending} onClick={() => submit.mutate()}>
                Submit for approval
              </Button>
            ) : null}
            {req.status === 'approved' && can('procurement.manage') ? (
              <Button variant="primary" icon={<ShoppingCart className="h-3.5 w-3.5" />} onClick={() => setDialog('order')}>
                Create purchase order
              </Button>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(r) => (
          <>
            {submit.outcome ? <OutcomeBanner outcome={submit.outcome} /> : null}
            {submit.error ? <ErrorBanner error={submit.error} /> : null}
            <Facts
              columns={3}
              items={[
                { label: 'Total (net)', value: <span className="nums font-semibold">{money(r.total)}</span> },
                { label: 'Needed by', value: date(r.needed_by) },
                { label: 'Created', value: date(r.created_at) },
                { label: 'Purchase order', value: r.po_id ? <Link className="text-accent-text hover:underline" to={`/procurement/purchase-orders/${r.po_id}`}>Open the order</Link> : 'Not ordered yet' },
                { label: 'Justification', value: r.justification || '–' },
              ]}
            />
            <DrawerSection title="Lines">
              <LinesTable lines={r.lines as Row[] | null} />
            </DrawerSection>
            <DrawerSection title="Approval">
              {r.approval ? <ApprovalSummary approval={r.approval} /> : <p className="text-sm text-fg-3">{r.status === 'draft' ? 'Not submitted yet. The approval route is decided by the policy when you submit.' : 'No approval request is attached.'}</p>}
            </DrawerSection>
          </>
        )}
      </QueryView>
      {dialog === 'order' && req ? <OrderRequisitionDialog requisition={req} onClose={() => setDialog(null)} /> : null}
      {dialog === 'cancel' && req ? (
        <ConfirmDialog title={`Cancel ${req.number}?`} body={<>{cancel.error ? <ErrorBanner error={cancel.error} className="mb-2" /> : null}The requisition is closed and a pending approval request is withdrawn. This cannot be undone.</>} confirmLabel="Cancel requisition" danger busy={cancel.isPending} onConfirm={() => cancel.mutate()} onClose={() => setDialog(null)} />
      ) : null}
    </Drawer>
  )
}

function RequisitionsTab() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { can } = useSession()
  const options = useOptions()
  const [adding, setAdding] = useState(false)
  const columns: Column<Requisition>[] = [
    { key: 'number', header: 'Number', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
    { key: 'title', header: 'Title', render: (r) => <span className="block min-w-[10rem]">{r.title}</span> },
    { key: 'requester', header: 'Requester', sortable: true, hideOnMobile: true },
    { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
    { key: 'created_at', header: 'Created', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.created_at)}</span> },
    { key: 'total', header: 'Total (net)', format: 'currency', sortable: true },
    { key: 'status', header: 'Status', sortable: true, render: (r) => <span className="flex flex-wrap gap-1"><StatusBadge status={r.status} /><SourceBadge row={r} /></span> },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number or title' },
    { key: 'status', label: 'Status', type: 'select', options: options.requisitionStatuses },
    { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
    { key: 'mine', label: 'Mine only', type: 'toggle' },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Requisition>
          path="/api/procurement/requisitions"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          defaultSort={{ key: 'created_at', order: 'desc' }}
          exportPath="/api/procurement/requisitions/export"
          onRowClick={(r) => navigate({ pathname: `/procurement/requisitions/${r.id}`, search: params.toString() })}
          selectedKey={id}
          toolbar={
            can('procurement.requisition', 'procurement.manage') ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                New requisition
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <RequisitionDrawer key={id} id={id} onClose={() => navigate({ pathname: '/procurement/requisitions', search: params.toString() })} /> : null}
      {adding ? <RequisitionForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- purchase orders ---------- */

function PurchaseOrderForm({ order, onClose }: { order?: PurchaseOrder; onClose: () => void }) {
  const navigate = useNavigate()
  const options = useOptions()
  const suppliers = useSupplierOptions(!order)
  const [lines, setLines] = useState<DraftLine[]>(
    order?.lines && order.lines.length > 0
      ? (order.lines as Row[]).map((l) => ({ item_id: String(l.item_id ?? ''), description: String(l.description ?? ''), quantity: String(l.quantity ?? 1), unit_price: String(l.unit_price ?? '') }))
      : [emptyLine()],
  )
  const write = useWrite<Record<string, string>, PurchaseOrder>(
    (v) =>
      order
        ? api.patch<PurchaseOrder>(`/api/procurement/purchase-orders/${order.id}`, { title: textOrUndefined(v.title), notes: textOrUndefined(v.notes), expected_date: textOrUndefined(v.expected_date), lines: toLines(lines) })
        : api.post<PurchaseOrder>('/api/procurement/purchase-orders', { supplier_id: v.supplier_id, title: textOrUndefined(v.title), department_id: textOrUndefined(v.department_id), expected_date: textOrUndefined(v.expected_date), notes: textOrUndefined(v.notes), lines: toLines(lines) }),
    {
      success: (po) => (order ? `Draft ${po.number} updated` : `Purchase order ${po.number} saved as a draft`),
      successBody: (po) => `${po.supplier}, ${money(po.net)} net. Submit it to start the approval.`,
      onSuccess: (po) => {
        onClose()
        navigate(`/procurement/purchase-orders/${po.id}`)
      },
    },
  )
  return (
    <FormDialog
      title={order ? `Edit draft ${order.number}` : 'New purchase order'}
      description={order ? 'Only drafts can be edited.' : 'Saved as a draft. It is not sent to the supplier; submitting starts the approval under the purchase order policy.'}
      width={760}
      fields={[
        ...(order ? [] : [{ name: 'supplier_id', label: 'Supplier', type: 'select' as const, required: true, options: suppliers }, { name: 'department_id', label: 'Department', type: 'select' as const, options: options.departments, placeholder: 'My department' }]),
        { name: 'title', label: 'Title', placeholder: 'Leave empty to name it after the first line' },
        { name: 'expected_date', label: 'Expected delivery', type: 'date' },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]}
      initial={order ? { title: order.title ?? '', expected_date: order.expected_date ?? '', notes: String(order.notes ?? '') } : {}}
      submitLabel={order ? 'Save changes' : 'Save draft'}
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    >
      {() => <LinesEditor lines={lines} onChange={setLines} />}
    </FormDialog>
  )
}

function PurchaseOrderDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can, session } = useSession()
  const query = useQuery({ queryKey: ['/api/procurement/purchase-orders', id], queryFn: () => api.get<PurchaseOrder>(`/api/procurement/purchase-orders/${id}`) })
  const po = query.data
  const [dialog, setDialog] = useState<'edit' | 'cancel' | null>(null)
  useAgentRecord(po ? { record_type: 'purchase_order', record_id: po.id, label: po.number } : null)
  const submit = useWrite<void, ActionOutcome>(() => api.post<ActionOutcome>(`/api/procurement/purchase-orders/${id}/submit`), { silent: true })
  const issue = useWrite<void, ActionOutcome>(() => api.post<ActionOutcome>(`/api/procurement/purchase-orders/${id}/issue`), { silent: true })
  const cancel = useWrite<void, PurchaseOrder>(() => api.post<PurchaseOrder>(`/api/procurement/purchase-orders/${id}/cancel`), { success: (r) => `Purchase order ${r.number} cancelled`, onSuccess: () => setDialog(null) })
  const prepare = can('procurement.manage') || (can('procurement.po.prepare') && po?.created_by === session.user.employee_id)
  const outcome = issue.outcome ?? submit.outcome
  return (
    <Drawer
      title={po ? `Purchase order ${po.number}` : 'Purchase order'}
      subtitle={po ? `${po.title} · ${po.supplier}` : undefined}
      badge={po ? <span className="flex gap-1"><StatusBadge status={po.status} /><SourceBadge row={po} /></span> : null}
      onClose={onClose}
      width={680}
      footer={
        po ? (
          <>
            <AskAboutRecord />
            {['draft', 'pending_approval', 'approved'].includes(po.status) && prepare ? (
              <Button variant="danger" icon={<Ban className="h-3.5 w-3.5" />} onClick={() => setDialog('cancel')}>
                Cancel order
              </Button>
            ) : null}
            {po.status === 'draft' && prepare ? (
              <>
                <Button icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setDialog('edit')}>
                  Edit draft
                </Button>
                <Button variant="primary" icon={<Send className="h-3.5 w-3.5" />} loading={submit.isPending} onClick={() => submit.mutate()} data-testid="po-submit">
                  Submit for approval
                </Button>
              </>
            ) : null}
            {po.status === 'approved' && can('procurement.manage') ? (
              <Button variant="primary" icon={<Send className="h-3.5 w-3.5" />} loading={issue.isPending} onClick={() => issue.mutate()}>
                Mark as issued
              </Button>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(o) => (
          <>
            {outcome ? <OutcomeBanner outcome={outcome} /> : null}
            {submit.error || issue.error ? <ErrorBanner error={submit.error ?? issue.error} /> : null}
            <Facts
              columns={3}
              items={[
                { label: 'Supplier', value: <Link className="text-accent-text hover:underline" to={`/procurement/suppliers/${o.supplier_id}`}>{o.supplier}</Link> },
                { label: 'Department', value: o.department ?? '–' },
                { label: 'Prepared by', value: o.created_by_name ?? '–' },
                { label: 'Order date', value: date(o.order_date) },
                { label: 'Expected delivery', value: date(o.expected_date) },
                { label: 'Payment terms', value: o.payment_terms ?? '–' },
                { label: 'Net', value: <span className="nums">{money(o.net)}</span> },
                { label: 'VAT', value: <span className="nums">{money(o.vat)}</span> },
                { label: 'Total', value: <span className="nums font-semibold">{money(o.total)}</span> },
              ]}
            />
            {o.notes ? <Note tone="info">{String(o.notes)}</Note> : null}
            {o.status === 'approved' ? <Note tone="info">Approved and ready to issue. Issuing records the order as sent to the supplier inside EnterpriseOS; it only reaches the supplier&apos;s system when a purchasing connector is connected.</Note> : null}
            {o.issued_at ? (
              <Note tone={o.transmitted_via ? 'ok' : 'warn'}>
                Issued {date(o.issued_at)}
                {o.transmitted_via ? ` via ${o.transmitted_via}` : ''}. {o.transmission_note}
              </Note>
            ) : null}
            <DrawerSection title="Lines">
              <LinesTable lines={o.lines as Row[] | null} received />
            </DrawerSection>
            <DrawerSection title="Approval">
              {o.approval ? <ApprovalSummary approval={o.approval} /> : <p className="text-sm text-fg-3">{o.status === 'draft' ? 'Not submitted yet. The approval route is decided by the policy when the order is submitted.' : 'No approval request is attached.'}</p>}
            </DrawerSection>
            <DrawerSection title="Deliveries">
              {(o.deliveries ?? []).length === 0 ? <p className="text-sm text-fg-3">No delivery is scheduled yet. Deliveries are created when the order is issued.</p> : <DataTable<Row> dense rows={o.deliveries as Row[]} rowKey={(r) => String(r.id)} columns={deliveryColumns.filter((c) => c.key !== 'supplier' && c.key !== 'po_number') as Column<Row>[]} />}
            </DrawerSection>
          </>
        )}
      </QueryView>
      {dialog === 'edit' && po ? <PurchaseOrderForm order={po} onClose={() => setDialog(null)} /> : null}
      {dialog === 'cancel' && po ? (
        <ConfirmDialog title={`Cancel ${po.number}?`} body={<>{cancel.error ? <ErrorBanner error={cancel.error} className="mb-2" /> : null}The order is closed and a pending approval request is withdrawn. This cannot be undone.</>} confirmLabel="Cancel order" danger busy={cancel.isPending} onConfirm={() => cancel.mutate()} onClose={() => setDialog(null)} />
      ) : null}
    </Drawer>
  )
}

function PurchaseOrdersTab() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { can } = useSession()
  const options = useOptions()
  const [adding, setAdding] = useState(false)
  const columns: Column<PurchaseOrder>[] = [
    { key: 'number', header: 'Number', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
    { key: 'title', header: 'Title', hideOnMobile: true, render: (r) => <span className="block min-w-[9rem]">{r.title}</span> },
    { key: 'supplier', header: 'Supplier', sortable: true, render: (r) => <span className="block min-w-[9rem]">{r.supplier}</span> },
    { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
    { key: 'order_date', header: 'Ordered', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.order_date)}</span> },
    { key: 'expected_date', header: 'Expected', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.expected_date)}</span> },
    { key: 'net', header: 'Net', format: 'currency', sortable: true, total: true },
    { key: 'total', header: 'Total', format: 'currency', sortable: true, total: true, hideOnMobile: true },
    { key: 'status', header: 'Status', sortable: true, render: (r) => <span className="flex flex-wrap gap-1"><StatusBadge status={r.status} /><SourceBadge row={r} /></span> },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number, title or supplier' },
    { key: 'status', label: 'Status', type: 'select', options: [{ value: 'pending', label: 'Pending (not yet issued)' }, ...options.poStatuses] },
    { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
    { key: 'period', label: 'Ordered in', type: 'select', options: options.periods, placeholder: 'Ordered: any time' },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<PurchaseOrder>
          path="/api/procurement/purchase-orders"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={['supplier_id']}
          defaultSort={{ key: 'order_date', order: 'desc' }}
          exportPath="/api/procurement/purchase-orders/export"
          onRowClick={(r) => navigate({ pathname: `/procurement/purchase-orders/${r.id}`, search: params.toString() })}
          selectedKey={id}
          summary={(page) => {
            const by = ((page as unknown as Row).by_status ?? []) as Row[]
            return by.length === 0 ? null : (
              <span className="flex flex-wrap gap-x-4 gap-y-1">
                {by.map((s) => (
                  <span key={String(s.status)} className="whitespace-nowrap">
                    {toLabel(s.status)}: <span className="nums font-medium text-fg">{String(s.count)}</span> <span className="nums text-fg-3">({money(s.net)})</span>
                  </span>
                ))}
              </span>
            )
          }}
          toolbar={
            can('procurement.manage', 'procurement.po.prepare') ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)} data-testid="new-po">
                New purchase order
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <PurchaseOrderDrawer key={id} id={id} onClose={() => navigate({ pathname: '/procurement/purchase-orders', search: params.toString() })} /> : null}
      {adding ? <PurchaseOrderForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- quotations and comparison ---------- */

function FromQuotationDialog({ quotation, onClose }: { quotation: { id: string; number?: string; name?: string }; onClose: () => void }) {
  const options = useOptions()
  const [submit, setSubmit] = useState(false)
  const write = useWrite<Record<string, string>, ActionOutcome>(
    (v) => api.post<ActionOutcome>('/api/procurement/purchase-orders/from-quotation', { quotation_id: quotation.id, quantity: numberOrUndefined(v.quantity), department_id: textOrUndefined(v.department_id), submit }),
    { silent: true },
  )
  return (
    <FormDialog
      title={`Purchase order from ${quotation.number ?? 'quotation'}`}
      description={quotation.name ? `Supplier: ${quotation.name}. Prices and terms are taken from the quotation.` : 'Prices and terms are taken from the quotation.'}
      fields={[
        { name: 'quantity', label: 'Quantity', type: 'number', min: 0, hint: 'Leave empty to use the quoted quantity.' },
        { name: 'department_id', label: 'Department', type: 'select', options: options.departments, placeholder: 'My department' },
      ]}
      submitLabel={submit ? 'Create and submit' : 'Create draft'}
      busy={write.isPending}
      error={write.error}
      outcome={write.outcome}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    >
      {() => (
        <>
          <Checkbox checked={submit} onChange={setSubmit} label="Submit for approval straight away" />
          {write.outcome?.record ? null : <p className="text-xs text-fg-3">Without this the order stays a draft that you can still edit.</p>}
        </>
      )}
    </FormDialog>
  )
}

const DEFAULT_WEIGHT_KEYS = ['price', 'delivery', 'quality', 'reliability', 'payment_terms', 'warranty']

export function ComparisonPanel({ quotationIds, itemId }: { quotationIds?: string[]; itemId?: string }) {
  const { can } = useSession()
  const [weights, setWeights] = useState<Record<string, string> | null>(null)
  const [applied, setApplied] = useState<Record<string, number> | null>(null)
  const [ordering, setOrdering] = useState<{ id: string; number?: string; name?: string } | null>(null)
  const body = { quotation_ids: quotationIds && quotationIds.length > 0 ? quotationIds : undefined, item_id: quotationIds && quotationIds.length > 0 ? undefined : itemId, weights: applied ?? undefined }
  const query = useQuery({
    queryKey: ['/api/procurement/quotations/compare', body],
    queryFn: () => api.post<Comparison>('/api/procurement/quotations/compare', body),
    enabled: Boolean(body.quotation_ids || body.item_id),
    placeholderData: (previous) => previous,
  })
  const data = query.data
  const criteria = (data?.criteria ?? []) as Row[]
  const keys = criteria.length > 0 ? criteria.map((c) => String(c.key)) : DEFAULT_WEIGHT_KEYS
  const current = weights ?? Object.fromEntries(keys.map((k) => [k, String((data?.weights as Row | undefined)?.[k] ?? '')]))
  const sum = keys.reduce((s, k) => s + (numberOrUndefined(current[k]) ?? 0), 0)
  if (!body.quotation_ids && !body.item_id) return <EmptyState compact title="Choose what to compare" body="Pick a catalogue item, or tick two or more quotations in the list." />
  return (
    <div className="space-y-3" data-testid="comparison-panel">
      <QueryView query={query}>
        {(c) => (
          <>
            <div className="rounded-lg border border-line bg-panel p-3">
              <div className="flex flex-wrap items-end gap-2">
                {criteria.map((criterion) => (
                  <Field key={String(criterion.key)} label={`${criterion.label} weight`} className="w-28">
                    <Input
                      type="number"
                      min={0}
                      max={100}
                      step="1"
                      aria-label={`${criterion.label} weight`}
                      value={current[String(criterion.key)] ?? ''}
                      onChange={(e) => setWeights({ ...current, [String(criterion.key)]: e.target.value })}
                    />
                  </Field>
                ))}
                <Button
                  variant="primary"
                  icon={<Scale className="h-3.5 w-3.5" />}
                  loading={query.isFetching}
                  disabled={!weights}
                  onClick={() => setApplied(Object.fromEntries(keys.map((k) => [k, numberOrUndefined(current[k]) ?? 0])))}
                >
                  Recalculate
                </Button>
                {applied ? (
                  <Button
                    variant="ghost"
                    onClick={() => {
                      setApplied(null)
                      setWeights(null)
                    }}
                  >
                    Reset to defaults
                  </Button>
                ) : null}
              </div>
              <p className={`mt-2 text-xs ${Math.round(sum) === 100 ? 'text-fg-3' : 'text-warn'}`}>
                Weights add up to <span className="nums font-medium">{number(sum)}</span>
                {Math.round(sum) === 100 ? '.' : '. They are used as entered, in proportion to each other; 100 in total is easiest to read.'} The server scores and ranks the quotations.
              </p>
            </div>
            <ComparisonBlockView block={{ type: 'comparison', title: c.title, criteria: c.criteria, items: c.items, weights: c.weights, recommendation: c.recommendation, price_basis: c.price_basis, note: c.note } as unknown as ComparisonBlock} />
            {can('procurement.manage', 'procurement.po.prepare') ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm text-fg-2">Create a purchase order from:</span>
                {(c.items as Row[]).map((item) => (
                  <Button key={String(item.id)} variant={item.recommended ? 'primary' : 'secondary'} size="sm" icon={<ShoppingCart className="h-3.5 w-3.5" />} onClick={() => setOrdering({ id: String(item.id), number: item.number, name: item.name })}>
                    {String(item.name)}
                  </Button>
                ))}
              </div>
            ) : null}
          </>
        )}
      </QueryView>
      {ordering ? <FromQuotationDialog quotation={ordering} onClose={() => setOrdering(null)} /> : null}
    </div>
  )
}

function QuotationsTab() {
  const [params, setParams] = useSearchParams()
  const catalog = useCatalog().data ?? []
  const { can } = useSession()
  const itemId = params.get('item_id') ?? ''
  const q = params.get('q') ?? ''
  const compare = params.get('view') === 'compare'
  const validOnly = params.get('valid_only') === 'true'
  const [picked, setPicked] = useState<string[]>([])
  const [ordering, setOrdering] = useState<Quotation | null>(null)
  const list = useQuery({
    queryKey: ['/api/procurement/quotations', { itemId, q, validOnly }],
    queryFn: () => api.get<Quotation[]>('/api/procurement/quotations', { item_id: itemId || undefined, q: q || undefined, valid_only: validOnly || undefined, limit: 200 }),
  })
  const { rows, sort, setSort } = useClientSort(list.data, { key: 'date', order: 'desc' })
  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))
  const quotedItems = catalog.filter((c) => !list.data || itemId === c.id || list.data.some((r) => r.item_id === c.id))
  const columns: Column<Quotation>[] = [
    { key: 'pick', header: '', width: '32px', render: (r) => <input type="checkbox" aria-label={`Compare ${r.number}`} className="h-4 w-4 accent-[rgb(var(--accent))]" checked={picked.includes(r.id)} onChange={() => toggle(r.id)} onClick={(e) => e.stopPropagation()} /> },
    { key: 'number', header: 'Number', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
    { key: 'supplier', header: 'Supplier', sortable: true, render: (r) => <span className="flex min-w-[9rem] flex-wrap items-center gap-1.5"><Link className="text-accent-text hover:underline" to={`/procurement/suppliers/${r.supplier_id}`}>{r.supplier}</Link>{r.preferred ? <Badge tone="info">Preferred</Badge> : null}</span> },
    { key: 'title', header: 'For', hideOnMobile: true },
    { key: 'date', header: 'Dated', sortable: true, hideOnMobile: true, format: 'date' },
    { key: 'valid_until', header: 'Valid until', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.valid_until)} {r.valid ? null : <Badge tone="warn">Expired</Badge>}</span> },
    { key: 'unit_price', header: 'Unit price', format: 'currency', sortable: true },
    { key: 'total', header: 'Total', format: 'currency', sortable: true },
    { key: 'delivery_days', header: 'Delivery', sortable: true, align: 'right', hideOnMobile: true, render: (r) => `${r.delivery_days} days` },
    { key: 'warranty_months', header: 'Warranty', sortable: true, align: 'right', hideOnMobile: true, render: (r) => `${r.warranty_months} mo` },
    ...(can('procurement.manage', 'procurement.po.prepare')
      ? [{ key: 'order', header: '', render: (r: Quotation) => <Button size="sm" disabled={!r.valid} title={r.valid ? undefined : 'This quotation has expired'} onClick={() => setOrdering(r)}>Order</Button> } as Column<Quotation>]
      : []),
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <div className="flex flex-wrap items-end gap-2 border-b border-line px-3 py-2.5">
          <Input type="search" aria-label="Search quotations" placeholder="Number, supplier or item" className="w-full xs:w-56" defaultValue={q} onKeyDown={(e) => { if (e.key === 'Enter') setParam('q', (e.target as HTMLInputElement).value) }} onBlur={(e) => { if (e.target.value !== q) setParam('q', e.target.value) }} />
          <Select aria-label="Catalogue item" className="w-auto max-w-[16rem]" value={itemId} onChange={(e) => setParam('item_id', e.target.value)} options={quotedItems.map((c) => ({ value: c.id, label: c.name }))} placeholder="Item: all" />
          <button type="button" aria-pressed={validOnly} onClick={() => setParam('valid_only', validOnly ? '' : 'true')} className={`h-8 rounded-md border px-2.5 text-sm ${validOnly ? 'border-accent bg-accent-soft text-accent-text' : 'border-line-strong bg-panel text-fg-2 hover:bg-sunken'}`}>
            Valid only
          </button>
          <div className="ml-auto flex items-center gap-2">
            <span className="text-xs text-fg-3">{picked.length > 0 ? `${picked.length} ticked` : itemId ? 'Comparing by item' : 'Tick quotations or pick an item'}</span>
            <Button variant={compare ? 'secondary' : 'primary'} icon={<Scale className="h-3.5 w-3.5" />} disabled={!compare && picked.length < 2 && !itemId} onClick={() => setParam('view', compare ? '' : 'compare')} data-testid="compare-toggle">
              {compare ? 'Hide comparison' : 'Compare'}
            </Button>
          </div>
        </div>
        <DataTable<Quotation> columns={columns} rows={rows} rowKey={(r) => r.id} loading={list.isLoading} error={list.error} onRetry={() => list.refetch()} sort={sort} onSort={setSort} />
      </Card>
      {compare ? (
        <Card>
          <CardHeader title="Supplier comparison" hint="Weighted scoring of the quotations on price, delivery, quality, reliability, payment terms and warranty." />
          <div className="mt-3">
            <ComparisonPanel key={`${picked.join(',')}|${itemId}`} quotationIds={picked.length >= 2 ? picked : undefined} itemId={itemId || undefined} />
          </div>
        </Card>
      ) : null}
      {ordering ? <FromQuotationDialog quotation={{ id: ordering.id, number: ordering.number, name: ordering.supplier }} onClose={() => setOrdering(null)} /> : null}
    </PageBody>
  )
}

/* ---------- deliveries ---------- */

const deliveryColumns: Column<Delivery>[] = [
  { key: 'number', header: 'Delivery', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
  { key: 'supplier', header: 'Supplier', sortable: true, render: (r) => <span className="block min-w-[9rem]">{(r as Row).supplier}</span> },
  { key: 'po_number', header: 'Order', hideOnMobile: true, render: (r) => ((r as Row).po_id ? <Link className="text-accent-text hover:underline" to={`/procurement/purchase-orders/${(r as Row).po_id}`} onClick={(e) => e.stopPropagation()}>{String((r as Row).po_number ?? 'Open order')}</Link> : '–') },
  { key: 'description', header: 'Description', hideOnMobile: true },
  { key: 'expected_date', header: 'Expected', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.expected_date)}</span> },
  { key: 'actual_date', header: 'Received', sortable: true, render: (r) => <span className="whitespace-nowrap">{r.actual_date ? date(r.actual_date) : '–'}</span> },
  {
    key: 'state',
    header: 'State',
    render: (r) => {
      const row = r as Row
      return (
        <span className="flex flex-wrap items-center gap-1">
          <StatusBadge status={String(row.state ?? row.status)} />
          {row.days_late ? <span className="nums whitespace-nowrap text-xs text-danger">{String(row.days_late)} days late</span> : null}
          {row.quality_ok === false ? <Badge tone="warn">Quality issue</Badge> : null}
          <SourceBadge row={row} />
        </span>
      )
    },
  },
]

function ReceiveDialog({ delivery, onClose }: { delivery: Delivery; onClose: () => void }) {
  const [qualityOk, setQualityOk] = useState(true)
  const write = useWrite<Record<string, string>, Delivery>((v) => api.post<Delivery>(`/api/procurement/deliveries/${delivery.id}/receive`, { actual_date: textOrUndefined(v.actual_date), quality_ok: qualityOk, note: textOrUndefined(v.note) }), {
    success: (d) => `Delivery ${d.number} recorded as received`,
    successBody: () => 'The purchase order status was updated.',
    onSuccess: onClose,
  })
  return (
    <FormDialog
      title={`Receive ${delivery.number}`}
      description={`${(delivery as Row).supplier ?? ''}. Expected ${date(delivery.expected_date)}.`}
      fields={[
        { name: 'actual_date', label: 'Received on', type: 'date', hint: 'Leave empty for today.' },
        { name: 'note', label: 'Note', type: 'textarea' },
      ]}
      submitLabel="Record receipt"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    >
      {() => <Checkbox checked={qualityOk} onChange={setQualityOk} label="Goods passed the quality check" />}
    </FormDialog>
  )
}

function DeliveriesTab() {
  const { can } = useSession()
  const options = useOptions()
  const [receiving, setReceiving] = useState<Delivery | null>(null)
  const columns: Column<Delivery>[] = [
    ...deliveryColumns,
    ...(can('procurement.manage')
      ? [{ key: 'receive', header: '', render: (r: Delivery) => (r.actual_date ? null : <Button size="sm" icon={<PackageCheck className="h-3.5 w-3.5" />} onClick={() => setReceiving(r)}>Receive</Button>) } as Column<Delivery>]
      : []),
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Delivery>
          path="/api/procurement/deliveries"
          columns={columns}
          rowKey={(r) => r.id}
          filters={[
            { key: 'state', label: 'State', type: 'select', options: DELIVERY_STATES },
            { key: 'period', label: 'Expected in', type: 'select', options: options.periods, placeholder: 'Expected: any time' },
          ]}
          passthrough={['supplier_id', 'po_id']}
          defaultSort={{ key: 'expected_date', order: 'desc' }}
          exportPath="/api/procurement/deliveries/export"
        />
      </Card>
      {receiving ? <ReceiveDialog delivery={receiving} onClose={() => setReceiving(null)} /> : null}
    </PageBody>
  )
}

/* ---------- module ---------- */

export default function ProcurementPage() {
  const { tabs, firstAllowed } = useModuleTabs([
    { to: '/procurement', label: 'Overview', end: true, permissions: ['procurement.read'] },
    { to: '/procurement/suppliers', label: 'Suppliers', permissions: ['procurement.read'] },
    { to: '/procurement/requisitions', label: 'Requisitions', permissions: ['procurement.requisition', 'procurement.dept.read', 'procurement.read'] },
    { to: '/procurement/purchase-orders', label: 'Purchase orders', permissions: ['procurement.read', 'procurement.dept.read'] },
    { to: '/procurement/quotations', label: 'Quotations', permissions: ['procurement.read'] },
    { to: '/procurement/deliveries', label: 'Deliveries', permissions: ['procurement.read'] },
  ])
  return (
    <ModulePage title="Procurement" description="Suppliers, requisitions, purchase orders, quotations and deliveries. Orders follow the approval policy before they are issued." module="procurement" tabs={tabs}>
      <Routes>
        <Route index element={firstAllowed === '/procurement' ? <Overview /> : <TabRedirect to={firstAllowed} />} />
        <Route path="suppliers" element={<SuppliersTab />} />
        <Route path="suppliers/:id" element={<SuppliersTab />} />
        <Route path="requisitions" element={<RequisitionsTab />} />
        <Route path="requisitions/:id" element={<RequisitionsTab />} />
        <Route path="purchase-orders" element={<PurchaseOrdersTab />} />
        <Route path="purchase-orders/:id" element={<PurchaseOrdersTab />} />
        <Route path="quotations" element={<QuotationsTab />} />
        <Route path="deliveries" element={<DeliveriesTab />} />
        <Route path="*" element={<UnknownTab to="/procurement" label="Procurement" />} />
      </Routes>
    </ModulePage>
  )
}


