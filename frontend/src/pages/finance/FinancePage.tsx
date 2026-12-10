import { useState } from 'react'
import { Route, Routes, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Download, Plus } from 'lucide-react'
import { api, downloadUrl } from '../../api/client'
import type { ActionOutcome, BudgetLine, BudgetVsActual, DepartmentSpending, FinanceOverview, FinancialReport, LedgerEntry, Row, TrialBalance } from '../../api/types'
import { date, dateTime, label as toLabel, money, percent, signedPercent } from '../../lib/format'
import { useOptions, useSession } from '../../state/session'
import { BarList, ChartWithTable, SegmentBar } from '../../components/charts'
import { DataTable, ExportMenu, ResourceTable, useClientSort, type Column } from '../../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined } from '../../components/FormDialog'
import { ModulePage, TabRedirect, UnknownTab, useModuleTabs } from '../../components/Module'
import { useWrite } from '../../components/Outcome'
import { QueryView } from '../../components/states'
import { Badge, Button, Card, CardHeader, Meter, Note, PageBody, Select, Stat, cx } from '../../components/ui'
import { AgeingTab, ExpensesTab, InvoicesTab } from './FinanceRecords'

function PeriodSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const options = useOptions()
  return <Select aria-label="Period" className="w-auto min-w-[10rem]" value={value} onChange={(e) => onChange(e.target.value)} options={options.periods.length ? options.periods : [{ value, label: toLabel(value) }]} />
}

function Change({ current, previous, upIsGood = true }: { current: number; previous: number | undefined; upIsGood?: boolean }) {
  if (!previous) return null
  const pct = ((current - previous) / Math.abs(previous)) * 100
  const good = upIsGood ? pct >= 0 : pct <= 0
  return <span className={cx('nums font-medium', good ? 'text-ok' : 'text-danger')}>{signedPercent(pct)}</span>
}

/* ---------- overview ---------- */

function Overview() {
  const [period, setPeriod] = useState('this_quarter')
  const overview = useQuery({ queryKey: ['/api/finance/overview', period], queryFn: () => api.get<FinanceOverview>('/api/finance/overview', { period }) })
  const spending = useQuery({ queryKey: ['/api/finance/department-spending', period], queryFn: () => api.get<DepartmentSpending>('/api/finance/department-spending', { period }) })
  return (
    <PageBody>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-2">{overview.data ? `${overview.data.period.label}, compared with ${overview.data.period.previous_label}. Figures come from the general ledger.` : 'Income and expenses from the general ledger.'}</p>
        <PeriodSelect value={period} onChange={setPeriod} />
      </div>
      <QueryView query={overview} rows={8}>
        {(d) => (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Revenue" value={money(d.revenue)} detail={<><Change current={d.revenue} previous={d.previous.revenue} /> vs {money(d.previous.revenue)}</>} />
              <Stat label="Expenses" value={money(d.expenses)} detail={<><Change current={d.expenses} previous={d.previous.expenses} upIsGood={false} /> vs {money(d.previous.expenses)}</>} />
              <Stat label="Net profit" value={money(d.net_profit)} detail={<><Change current={d.net_profit} previous={d.previous.net_profit} /> vs {money(d.previous.net_profit)}</>} />
              <Stat label="Margin" value={percent(d.margin_pct)} detail="Net profit as a share of revenue" />
            </div>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Cash received" value={money(d.cash_received)} detail="Customer payments recorded" />
              <Stat label="Cash paid" value={money(d.cash_paid)} detail="Supplier payments and reimbursements recorded" />
              <Stat label="Receivables outstanding" value={money(d.receivables_outstanding)} detail={`${money(d.receivables_overdue)} overdue`} tone={d.receivables_overdue > 0 ? 'danger' : undefined} to="/finance/receivables" />
              <Stat label="Payables outstanding" value={money(d.payables_outstanding)} detail={`${money(d.payables_overdue)} overdue`} tone={d.payables_overdue > 0 ? 'danger' : undefined} to="/finance/payables" />
            </div>
            <Note tone="info">{d.payment_note}</Note>
            <Card>
              <CardHeader title="Income and expenses" hint="Monthly, last 12 months. The current month is partial." />
              <div className="mt-3">
                <ChartWithTable
                  kind="line"
                  data={d.monthly as Row[]}
                  xKey="label"
                  xLabel="Month"
                  height={260}
                  series={[
                    { key: 'revenue', label: 'Revenue', format: 'currency' },
                    { key: 'expenses', label: 'Expenses', format: 'currency' },
                    { key: 'net_profit', label: 'Net profit', format: 'currency' },
                  ]}
                />
              </div>
            </Card>
            <div className="grid gap-4 xl:grid-cols-2">
              <Card>
                <CardHeader title="Revenue by account" hint={d.period.label} />
                <div className="mt-3">
                  <BarList format="currency" items={(d.revenue_by_account as Row[]).map((a) => ({ key: a.code, label: `${a.code} ${a.name}`, value: a.amount }))} />
                </div>
              </Card>
              <Card>
                <CardHeader title="Expenses by account" hint={d.period.label} />
                <div className="mt-3">
                  <BarList format="currency" tone="violet" items={(d.expenses_by_account as Row[]).slice(0, 8).map((a) => ({ key: a.code, label: `${a.code} ${a.name}`, value: a.amount }))} />
                </div>
              </Card>
            </div>
          </>
        )}
      </QueryView>
      <Card>
        <CardHeader title="Department-wise spending" hint={spending.data?.note ?? 'Operating spend per department and category.'} />
        <div className="mt-3">
          <QueryView query={spending} compact>
            {(d) => (
              <div className="scroll-thin overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-fg-3">
                      <th className="px-2 py-1.5 font-medium">Department</th>
                      <th className="px-2 py-1.5 text-right font-medium">Spend</th>
                      <th className="px-2 py-1.5 text-right font-medium">Previous</th>
                      <th className="px-2 py-1.5 text-right font-medium">Change</th>
                      {d.payroll_included ? <th className="px-2 py-1.5 text-right font-medium">Payroll (simulated)</th> : null}
                      <th className="px-2 py-1.5 font-medium">Largest categories</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(d.departments as Row[]).map((r) => (
                      <tr key={r.department_id} className="border-b border-line/70 last:border-0">
                        <td className="px-2 py-1.5 font-medium text-fg">{r.department}</td>
                        <td className="nums px-2 py-1.5 text-right">{money(r.spend)}</td>
                        <td className="nums px-2 py-1.5 text-right text-fg-2">{money(r.previous_spend)}</td>
                        <td className={cx('nums px-2 py-1.5 text-right', r.change_pct > 0 ? 'text-danger' : 'text-ok')}>{signedPercent(r.change_pct)}</td>
                        {d.payroll_included ? <td className="nums px-2 py-1.5 text-right text-fg-2">{r.payroll === null || r.payroll === undefined ? 'Restricted' : money(r.payroll)}</td> : null}
                        <td className="px-2 py-1.5">
                          <span className="flex flex-wrap gap-1">
                            {(r.categories as Row[]).slice(0, 3).map((c) => (
                              <Badge key={c.category}>
                                {c.category_label} <span className="nums font-semibold">{money(c.amount)}</span>
                              </Badge>
                            ))}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr className="border-t border-line-strong font-medium">
                      <td className="px-2 py-1.5">Total</td>
                      <td className="nums px-2 py-1.5 text-right">{money(d.total_spend)}</td>
                      <td colSpan={d.payroll_included ? 4 : 3} />
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </QueryView>
        </div>
      </Card>
    </PageBody>
  )
}

/* ---------- budgets ---------- */

function BudgetForm({ year, quarter, onClose }: { year: number; quarter: number; onClose: () => void }) {
  const options = useOptions()
  const write = useWrite<Record<string, string>, ActionOutcome>(
    (v) =>
      api.post<ActionOutcome>('/api/finance/budgets', {
        department_id: v.department_id,
        category: v.category,
        fiscal_year: numberOrUndefined(v.fiscal_year),
        quarter: numberOrUndefined(v.quarter),
        amount: numberOrUndefined(v.amount),
        notes: textOrUndefined(v.notes),
      }),
    { silent: true },
  )
  return (
    <FormDialog
      title="Create or change a budget line"
      description="A budget change is high risk: it is applied only after the approval chain approves it."
      fields={[
        { name: 'department_id', label: 'Department', type: 'select', required: true, options: options.departments },
        { name: 'category', label: 'Category', type: 'select', required: true, options: options.expenseCategories },
        { name: 'fiscal_year', label: 'Fiscal year', type: 'number', required: true },
        {
          name: 'quarter',
          label: 'Quarter',
          type: 'select',
          required: true,
          options: [1, 2, 3, 4].map((q) => ({ value: String(q), label: `Q${q}` })),
        },
        { name: 'amount', label: 'New budget (EUR)', type: 'number', required: true, min: 0 },
        { name: 'notes', label: 'Reason', type: 'textarea' },
      ]}
      initial={{ fiscal_year: String(year), quarter: String(quarter) }}
      submitLabel="Submit for approval"
      busy={write.isPending}
      error={write.error}
      outcome={write.outcome}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function Budgets() {
  const { can } = useSession()
  const options = useOptions()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const fiscalYear = params.get('fiscal_year') ?? ''
  const quarter = params.get('quarter') ?? ''
  const department = params.get('department_id') ?? ''
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  const query = useQuery({
    queryKey: ['/api/finance/budget-vs-actual', fiscalYear, quarter, department],
    queryFn: () => api.get<BudgetVsActual>('/api/finance/budget-vs-actual', { fiscal_year: fiscalYear, quarter, department_id: department }),
  })
  const lines = useClientSort<BudgetLine>(query.data?.lines, { key: 'variance', order: 'desc' })
  const year = query.data?.fiscal_year ?? new Date().getFullYear()
  const lineColumns: Column<BudgetLine>[] = [
    { key: 'department', header: 'Department', sortable: true },
    { key: 'category_label', header: 'Category', sortable: true },
    { key: 'budget', header: 'Budget', format: 'currency', sortable: true },
    { key: 'actual', header: 'Actual', format: 'currency', sortable: true },
    { key: 'variance', header: 'Variance', sortable: true, align: 'right', render: (r) => <span className={(r.variance ?? 0) > 0 ? 'text-danger' : 'text-ok'}>{money(r.variance)}</span> },
    {
      key: 'used_pct',
      header: 'Used',
      sortable: true,
      width: '22%',
      render: (r) => (
        <div className="flex min-w-[120px] items-center gap-2">
          <Meter value={r.used_pct} tone={r.over_budget ? 'danger' : (r.used_pct ?? 0) > 85 ? 'warn' : 'info'} />
          <span className="nums w-12 shrink-0 text-right text-xs">{percent(r.used_pct, 0)}</span>
          {r.over_budget ? <Badge tone="danger">Over</Badge> : null}
        </div>
      ),
    },
  ]
  return (
    <PageBody>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Select aria-label="Fiscal year" className="w-auto" value={fiscalYear} onChange={(e) => set('fiscal_year', e.target.value)} options={[year - 1, year, year + 1].map((y) => ({ value: String(y), label: String(y) }))} placeholder="Current year" />
          <Select aria-label="Quarter" className="w-auto" value={quarter} onChange={(e) => set('quarter', e.target.value)} options={[1, 2, 3, 4].map((q) => ({ value: String(q), label: `Q${q}` }))} placeholder="Current quarter" />
          <Select aria-label="Department" className="w-auto" value={department} onChange={(e) => set('department_id', e.target.value)} options={options.departments} placeholder="All departments" />
        </div>
        <div className="flex items-center gap-2">
          <ExportMenu path="/api/finance/budgets/export" params={{ fiscal_year: fiscalYear || undefined, quarter: quarter || undefined, department_id: department || undefined }} />
          {can('finance.manage') ? (
            <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
              Create budget
            </Button>
          ) : null}
        </div>
      </div>
      <QueryView query={query} rows={8}>
        {(d) => (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label={`Budget, ${d.label}`} value={money((d.totals as Row).budget)} />
              <Stat label="Actual" value={money((d.totals as Row).actual)} detail={d.to_date ? `Through ${date(d.actual_through)}` : 'Full quarter'} />
              <Stat label="Variance" value={money((d.totals as Row).variance)} detail={(d.totals as Row).variance > 0 ? 'Over budget' : 'Under budget'} tone={(d.totals as Row).variance > 0 ? 'danger' : 'ok'} />
              <Stat label="Budget used" value={percent((d.totals as Row).used_pct)} detail={`${percent(d.elapsed_pct, 0)} of the quarter has elapsed`} />
            </div>
            <Card>
              <CardHeader title="Budget against actual by department" hint={d.note} />
              <div className="mt-3">
                <ChartWithTable
                  kind="bar"
                  data={d.departments as Row[]}
                  xKey="department"
                  xLabel="Department"
                  series={[
                    { key: 'budget', label: 'Budget', format: 'currency' },
                    { key: 'actual', label: 'Actual', format: 'currency' },
                  ]}
                />
              </div>
            </Card>
            <Card pad={false}>
              <div className="px-4 pt-4">
                <CardHeader title="Budget lines" hint="Department by category. Sorted with the largest overrun first." />
              </div>
              <div className="mt-3">
                <DataTable columns={lineColumns} rows={lines.rows} rowKey={(r) => String(r.budget_id ?? `${r.department_id}-${r.category}`)} sort={lines.sort} onSort={lines.setSort} />
              </div>
            </Card>
          </>
        )}
      </QueryView>
      {adding ? <BudgetForm year={year} quarter={query.data?.quarter ?? 1} onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- ledger ---------- */

const ledgerColumns: Column<LedgerEntry>[] = [
  { key: 'date', header: 'Date', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.date)}</span> },
  { key: 'journal_id', header: 'Journal', hideOnMobile: true, render: (r) => <code className="font-mono text-xs text-fg-2">{r.journal_id}</code> },
  { key: 'account_code', header: 'Account', sortable: true, sortKey: 'account', render: (r) => <span className="whitespace-nowrap">{r.account_code} <span className="text-fg-2">{r.account_name}</span></span> },
  { key: 'memo', header: 'Memo', render: (r) => <span className="block min-w-[12rem]">{r.memo}</span> },
  { key: 'department', header: 'Department', hideOnMobile: true },
  { key: 'debit', header: 'Debit', sortable: true, total: true, align: 'right', render: (r) => (r.debit ? money(r.debit) : '') },
  { key: 'credit', header: 'Credit', sortable: true, total: true, align: 'right', render: (r) => (r.credit ? money(r.credit) : '') },
]

function Ledger() {
  const options = useOptions()
  const [period, setPeriod] = useState('this_quarter')
  const trial = useQuery({ queryKey: ['/api/finance/ledger/accounts', period], queryFn: () => api.get<TrialBalance>('/api/finance/ledger/accounts', { period }) })
  const accounts = ((trial.data?.accounts ?? []) as Row[]).map((a) => ({ value: String(a.code), label: `${a.code} ${a.name}` }))
  return (
    <PageBody>
      <Card pad={false}>
        <div className="flex flex-wrap items-start justify-between gap-2 px-4 pt-4">
          <CardHeader title="General ledger overview" hint="Movement in the period and the balance per account (double entry: debits equal credits)." />
          <PeriodSelect value={period} onChange={setPeriod} />
        </div>
        <div className="mt-3">
          <QueryView query={trial} compact>
            {(d) => (
              <div className="scroll-thin max-h-[360px] overflow-y-auto">
                <DataTable<Row>
                  dense
                  rows={d.accounts as Row[]}
                  rowKey={(r) => String(r.code)}
                  totals={d.totals}
                  columns={[
                    { key: 'code', header: 'Account', render: (r) => <span className="whitespace-nowrap font-medium">{r.code}</span> },
                    { key: 'name', header: 'Name' },
                    { key: 'type', header: 'Type', render: (r) => toLabel(r.type), hideOnMobile: true },
                    { key: 'debit', header: 'Debit', format: 'currency', total: true },
                    { key: 'credit', header: 'Credit', format: 'currency', total: true },
                    { key: 'balance', header: 'Balance', format: 'currency' },
                  ]}
                />
              </div>
            )}
          </QueryView>
        </div>
      </Card>
      <Card pad={false}>
        <div className="px-4 pt-4">
          <CardHeader title="Ledger entries" hint="Generated from invoices, payments, expenses and payroll runs." />
        </div>
        <ResourceTable<LedgerEntry>
          path="/api/finance/ledger"
          columns={ledgerColumns}
          rowKey={(r) => r.id}
          defaultSort={{ key: 'date', order: 'desc' }}
          exportPath="/api/finance/ledger/export"
          passthrough={['date_from', 'date_to']}
          filters={[
            { key: 'q', label: 'Search', type: 'search', placeholder: 'Memo or journal' },
            { key: 'account', label: 'Account', type: 'select', options: accounts },
            { key: 'period', label: 'Period', type: 'select', options: options.periods, placeholder: 'Period: any time' },
            {
              key: 'source_type',
              label: 'Source',
              type: 'select',
              options: ['invoice', 'payment', 'expense', 'reimbursement', 'payroll'].map((v) => ({ value: v, label: toLabel(v) })),
            },
          ]}
        />
      </Card>
    </PageBody>
  )
}

/* ---------- reports ---------- */

function Reports() {
  const [period, setPeriod] = useState('this_quarter')
  const report = useQuery({ queryKey: ['/api/finance/reports/financial', period], queryFn: () => api.get<FinancialReport>('/api/finance/reports/financial', { period }) })
  return (
    <PageBody>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-2">Management report computed from live records when you open it. Generating it is recorded in the audit log.</p>
        <div className="flex flex-wrap items-center gap-2">
          <PeriodSelect value={period} onChange={setPeriod} />
          <a href={downloadUrl('/api/finance/reports/financial', { period, format: 'xlsx' })} download className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-panel px-3 text-sm font-medium text-fg hover:bg-sunken">
            <Download className="h-3.5 w-3.5" aria-hidden />
            Excel
          </a>
          <a href={downloadUrl('/api/finance/reports/financial', { period, format: 'md' })} download className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-panel px-3 text-sm font-medium text-fg hover:bg-sunken">
            <Download className="h-3.5 w-3.5" aria-hidden />
            Markdown
          </a>
        </div>
      </div>
      <QueryView query={report} rows={10}>
        {(d) => (
          <>
            <Card>
              <CardHeader title={d.title} hint={`${d.period.label} (${date(d.period.start)} to ${date(d.period.end)}), compared with ${d.period.previous_label}. Generated ${dateTime(d.generated_at)} UTC.`} />
              <div className="mt-3 scroll-thin overflow-x-auto">
                <table className="w-full max-w-[720px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-fg-3">
                      <th className="px-2 py-1.5 font-medium">Profit and loss</th>
                      <th className="px-2 py-1.5 text-right font-medium">Current</th>
                      <th className="px-2 py-1.5 text-right font-medium">Previous</th>
                      <th className="px-2 py-1.5 text-right font-medium">Change</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(d.summary as Row[]).map((row) => (
                      <tr key={row.metric} className="border-b border-line/70 last:border-0">
                        <td className="px-2 py-1.5 font-medium">{row.metric}</td>
                        <td className="nums px-2 py-1.5 text-right">{money(row.current)}</td>
                        <td className="nums px-2 py-1.5 text-right text-fg-2">{money(row.previous)}</td>
                        <td className="nums px-2 py-1.5 text-right">{signedPercent(row.change_pct)}</td>
                      </tr>
                    ))}
                    <tr>
                      <td className="px-2 py-1.5 font-medium">Margin</td>
                      <td className="nums px-2 py-1.5 text-right">{percent(d.margin_pct)}</td>
                      <td colSpan={2} />
                    </tr>
                  </tbody>
                </table>
              </div>
            </Card>
            <div className="grid gap-4 xl:grid-cols-2">
              <Card pad={false}>
                <div className="px-4 pt-4">
                  <CardHeader title="Revenue and expenses by account" hint="From the general ledger." />
                </div>
                <div className="mt-3 scroll-thin max-h-[360px] overflow-y-auto">
                  <DataTable<Row>
                    dense
                    rows={d.accounts as Row[]}
                    rowKey={(r) => String(r.code)}
                    columns={[
                      { key: 'code', header: 'Account' },
                      { key: 'name', header: 'Name' },
                      { key: 'type', header: 'Type', render: (r) => toLabel(r.type) },
                      { key: 'amount', header: 'Amount', format: 'currency' },
                    ]}
                  />
                </div>
              </Card>
              <Card pad={false}>
                <div className="px-4 pt-4">
                  <CardHeader title={`Budget against actual, ${String((d.budget as Row).label)}`} hint={String((d.budget as Row).note ?? '')} />
                </div>
                <div className="mt-3">
                  <DataTable<Row>
                    dense
                    rows={(d.budget as Row).departments as Row[]}
                    rowKey={(r) => String(r.department_id)}
                    totals={(d.budget as Row).totals as Record<string, number>}
                    columns={[
                      { key: 'department', header: 'Department' },
                      { key: 'budget', header: 'Budget', format: 'currency', total: true },
                      { key: 'actual', header: 'Actual', format: 'currency', total: true },
                      { key: 'variance', header: 'Variance', format: 'currency', total: true },
                      { key: 'used_pct', header: 'Used', format: 'percent' },
                    ]}
                  />
                </div>
              </Card>
            </div>
            <div className="grid gap-4 xl:grid-cols-2">
              {(['receivables', 'payables'] as const).map((side) => (
                <Card key={side}>
                  <CardHeader title={side === 'receivables' ? 'Receivables ageing' : 'Payables ageing'} hint={`${money(d[side].total_outstanding)} outstanding, ${money(d[side].total_overdue)} overdue in ${d[side].overdue_count} invoices.`} />
                  <div className="mt-3">
                    <SegmentBar segments={d[side].buckets.map((b) => ({ key: b.key, label: b.label, value: b.amount, detail: `${b.count} invoices` }))} />
                  </div>
                </Card>
              ))}
            </div>
            <Note tone="info">{d.payment_note}</Note>
          </>
        )}
      </QueryView>
    </PageBody>
  )
}

/* ---------- module ---------- */

export default function FinancePage() {
  const { tabs, firstAllowed } = useModuleTabs([
    { to: '/finance', label: 'Overview', end: true, permissions: ['finance.read'] },
    { to: '/finance/invoices', label: 'Invoices', permissions: ['finance.read', 'finance.ap_po.read'] },
    { to: '/finance/payables', label: 'Payables', permissions: ['finance.read', 'finance.ap_po.read'] },
    { to: '/finance/receivables', label: 'Receivables', permissions: ['finance.read'] },
    { to: '/finance/expenses', label: 'Expenses', permissions: ['expenses.submit', 'finance.dept.read', 'finance.read'] },
    { to: '/finance/budgets', label: 'Budgets', permissions: ['finance.read', 'finance.dept.read'] },
    { to: '/finance/ledger', label: 'Ledger', permissions: ['finance.read'] },
    { to: '/finance/reports', label: 'Reports', permissions: ['finance.read'] },
  ])
  return (
    <ModulePage title="Finance" description="Invoices, payables and receivables, expenses, budgets, the general ledger and management reporting. All amounts in EUR." module="finance" tabs={tabs}>
      <Routes>
        <Route index element={firstAllowed === '/finance' ? <Overview /> : <TabRedirect to={firstAllowed} />} />
        <Route path="invoices" element={<InvoicesTab />} />
        <Route path="invoices/:id" element={<InvoicesTab />} />
        <Route path="payables" element={<AgeingTab type="AP" key="AP" />} />
        <Route path="receivables" element={<AgeingTab type="AR" key="AR" />} />
        <Route path="expenses" element={<ExpensesTab />} />
        <Route path="budgets" element={<Budgets />} />
        <Route path="ledger" element={<Ledger />} />
        <Route path="reports" element={<Reports />} />
        <Route path="*" element={<UnknownTab to="/finance" label="Finance" />} />
      </Routes>
    </ModulePage>
  )
}
