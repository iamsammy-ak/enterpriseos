import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowDownRight, ArrowRight, ArrowUpRight, CircleAlert, Info, Lightbulb, ListChecks } from 'lucide-react'
import { api } from '../api/client'
import type { Dashboard as DashboardData, DashboardKpi, Row, Widget } from '../api/types'
import { byFormat, date, dateTime, label as toLabel, money, percent, signedPercent } from '../lib/format'
import { useOptions, useSession } from '../state/session'
import { AskAgent } from '../agent/AgentDock'
import { BarList, ChartWithTable, SegmentBar } from '../components/charts'
import { Badge, Card, CardHeader, LocalTabs, Meter, PageBody, PageHeader, Select, StatusBadge, cx } from '../components/ui'
import { ErrorState, LoadingBlock, RestrictedTile } from '../components/states'

/** For most figures up is good; for costs and queues it is not. */
const UP_IS_BAD = new Set(['total_expenses', 'outstanding_invoices', 'pending_purchase_orders', 'pending_approvals'])

function KpiTile({ kpi }: { kpi: DashboardKpi }) {
  if (!kpi.allowed) return <RestrictedTile title={kpi.label} reason={kpi.detail && kpi.detail !== 'Restricted for your role' ? kpi.detail : null} />
  const change = kpi.change_pct
  const good = change === null || change === undefined ? null : UP_IS_BAD.has(kpi.key) ? change <= 0 : change >= 0
  const body = (
    <>
      <div className="text-xs text-fg-3">{kpi.label}</div>
      <div className="nums mt-1 break-words text-lg font-semibold leading-7 tracking-tight text-fg sm:text-[1.375rem]">{byFormat(kpi.value, kpi.format)}</div>
      <div className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs">
        {change !== null && change !== undefined ? (
          <span className={cx('nums inline-flex items-center gap-0.5 font-medium', good ? 'text-ok' : 'text-danger')}>
            {change >= 0 ? <ArrowUpRight className="h-3 w-3" aria-hidden /> : <ArrowDownRight className="h-3 w-3" aria-hidden />}
            {signedPercent(change)}
          </span>
        ) : null}
        {kpi.detail ? <span className="text-fg-3">{kpi.detail}</span> : null}
      </div>
    </>
  )
  const base = 'block min-h-[96px] rounded-lg border border-line bg-panel p-3.5 shadow-card'
  return kpi.link ? (
    <Link to={kpi.link} className={cx(base, 'transition-colors hover:border-accent/50')} data-kpi={kpi.key}>
      {body}
    </Link>
  ) : (
    <div className={base} data-kpi={kpi.key}>
      {body}
    </div>
  )
}

function WidgetCard<T>({ title, hint, widget, children, actions, className }: { title: string; hint?: ReactNode; widget: Widget; children: (data: T) => ReactNode; actions?: ReactNode; className?: string }) {
  if (!widget.allowed) return <RestrictedTile title={title} reason={widget.reason && widget.reason !== 'Restricted for your role' ? widget.reason : null} className={className} />
  return (
    <Card className={className}>
      <CardHeader title={title} hint={hint} actions={actions} />
      <div className="mt-3">{children(widget.data as T)}</div>
    </Card>
  )
}

const SEVERITY_ICON: Record<string, ReactNode> = {
  high: <CircleAlert className="h-4 w-4 text-danger" aria-label="High" />,
  medium: <AlertTriangle className="h-4 w-4 text-warn" aria-label="Medium" />,
  low: <Info className="h-4 w-4 text-fg-3" aria-label="Low" />,
  warning: <AlertTriangle className="h-4 w-4 text-warn" aria-label="Warning" />,
  action: <ListChecks className="h-4 w-4 text-accent" aria-label="Action" />,
  info: <Info className="h-4 w-4 text-fg-3" aria-label="Information" />,
}

function Ageing({ data }: { data: Row }) {
  const [side, setSide] = useState<'receivables' | 'payables'>('receivables')
  const part = data[side] as { buckets: { key: string; label: string; count: number; amount: number }[]; total_outstanding: number; total_overdue: number; overdue_count: number; top: Row[] }
  return (
    <div>
      <LocalTabs
        value={side}
        onChange={setSide}
        tabs={[
          { value: 'receivables', label: 'Receivables' },
          { value: 'payables', label: 'Payables' },
        ]}
      />
      <div className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <div>
          <span className="nums text-lg font-semibold text-fg">{money(part.total_outstanding)}</span> <span className="text-xs text-fg-3">outstanding</span>
        </div>
        <div className="text-sm">
          <span className="nums font-medium text-danger">{money(part.total_overdue)}</span>{' '}
          <span className="text-xs text-fg-3">
            overdue in {part.overdue_count} {part.overdue_count === 1 ? 'invoice' : 'invoices'}
          </span>
        </div>
      </div>
      <div className="mt-3">
        <SegmentBar segments={part.buckets.map((b) => ({ key: b.key, label: b.label, value: b.amount, detail: `${b.count} ${b.count === 1 ? 'invoice' : 'invoices'}` }))} />
      </div>
      <div className="mt-3 border-t border-line pt-2">
        <div className="mb-1 text-xs font-medium text-fg-3">Largest open balances</div>
        <ul className="divide-y divide-line/70 text-sm">
          {part.top.map((row) => (
            <li key={row.counterparty} className="flex items-baseline justify-between gap-3 py-1">
              <span className="min-w-0 truncate text-fg">{row.counterparty}</span>
              <span className="nums shrink-0 text-fg">
                {money(row.outstanding)}
                {row.overdue > 0 ? <span className="ml-2 text-xs text-danger">{money(row.overdue)} overdue</span> : null}
              </span>
            </li>
          ))}
        </ul>
        <Link to={side === 'receivables' ? '/finance/receivables' : '/finance/payables'} className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-accent-text hover:underline">
          Open {side} <ArrowRight className="h-3 w-3" />
        </Link>
      </div>
    </div>
  )
}

function MyWork({ data }: { data: Row }) {
  const tasks = (data.tasks ?? []) as Row[]
  const requests = (data.requests ?? []) as Row[]
  const leave = (data.leave ?? []) as Row[]
  const expenses = (data.expenses ?? []) as Row[]
  const attention = (data.attention ?? []) as Row[]
  const balance = data.leave_balance as Row | null
  return (
    <div className="grid gap-x-6 gap-y-4 md:grid-cols-2 xl:grid-cols-4">
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-fg-3">Needs your attention</h3>
        {attention.length === 0 ? (
          <p className="text-sm text-fg-3">Nothing is waiting for you.</p>
        ) : (
          <ul className="space-y-1">
            {attention.map((item) => (
              <li key={item.kind}>
                <Link to={item.link} className="flex items-start gap-2 rounded px-1 py-0.5 text-sm text-fg hover:bg-sunken">
                  <span className="mt-0.5 shrink-0">{SEVERITY_ICON[item.severity] ?? SEVERITY_ICON.info}</span>
                  {item.title}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-fg-3">My tasks</h3>
        {tasks.length === 0 ? (
          <p className="text-sm text-fg-3">No open tasks.</p>
        ) : (
          <ul className="space-y-1.5">
            {tasks.slice(0, 5).map((t) => (
              <li key={t.id} className="text-sm">
                <div className="text-fg">{t.title}</div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs text-fg-3">
                  {t.project} <StatusBadge status={t.overdue ? 'overdue' : t.status} /> due {date(t.due_date)}
                </div>
              </li>
            ))}
          </ul>
        )}
        <Link to="/projects?mine=1" className="mt-1.5 inline-block text-xs font-medium text-accent-text hover:underline">
          All my tasks
        </Link>
      </div>
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-fg-3">My requests</h3>
        {requests.length === 0 ? (
          <p className="text-sm text-fg-3">No open requests.</p>
        ) : (
          <ul className="space-y-1.5">
            {requests.slice(0, 5).map((r) => (
              <li key={r.id} className="text-sm">
                <Link to={`/approvals?request=${r.id}`} className="text-fg hover:underline">
                  {r.title}
                </Link>
                <div className="flex flex-wrap items-center gap-1.5 text-xs text-fg-3">
                  {r.number} <StatusBadge status={r.status} /> {r.amount ? money(r.amount) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-fg-3">Leave and expenses</h3>
        {balance ? (
          <div className="text-sm text-fg">
            <span className="nums font-semibold">{byFormat(balance.remaining, 'number')}</span> leave days remaining in {balance.year}
            <div className="nums text-xs text-fg-3">
              {byFormat(balance.used, 'number')} used, {byFormat(balance.pending, 'number')} pending
            </div>
          </div>
        ) : null}
        {leave.slice(0, 2).map((l) => (
          <div key={l.id} className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-fg-2">
            {date(l.start_date)} to {date(l.end_date)} <StatusBadge status={l.status} />
          </div>
        ))}
        <ul className="mt-2 space-y-1">
          {expenses.slice(0, 3).map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-2 text-sm">
              <span className="min-w-0 truncate text-fg">{e.description}</span>
              <span className="nums flex items-center gap-1.5 text-fg-2">
                {money(e.amount)} <StatusBadge status={e.status} />
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

export default function Dashboard() {
  const { session } = useSession()
  const options = useOptions()
  const [period, setPeriod] = useState('this_quarter')
  const query = useQuery({ queryKey: ['/api/dashboard', period], queryFn: () => api.get<DashboardData>('/api/dashboard', { period }) })
  const data = query.data

  return (
    <div>
      <PageHeader
        title="Executive Dashboard"
        description={
          data ? (
            <>
              {data.personal_view ? 'Your personal workspace: your own work plus the company figures your role may see. ' : `${session.company.name}, ${data.period.label}. `}
              <span className="text-fg-3">
                {data.label}, as of {date(data.as_of)}.
              </span>
            </>
          ) : (
            'Company figures computed from live records.'
          )
        }
        actions={
          <>
            <Select aria-label="Period" className="w-auto min-w-[10rem]" value={period} onChange={(e) => setPeriod(e.target.value)} options={options.periods.length ? options.periods : [{ value: 'this_quarter', label: 'This quarter' }]} />
            <AskAgent module="dashboard" />
          </>
        }
      />
      <PageBody>
        {query.isLoading ? (
          <LoadingBlock rows={8} />
        ) : query.error || !data ? (
          <ErrorState error={query.error} onRetry={() => query.refetch()} />
        ) : (
          <>
            <section aria-label="Key figures" className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpi-grid">
              {data.kpis.map((kpi) => (
                <KpiTile key={kpi.key} kpi={kpi} />
              ))}
            </section>

            <WidgetCard<Row> title={data.personal_view ? 'My work' : 'My work and queues'} widget={data.my_work}>
              {(d) => <MyWork data={d} />}
            </WidgetCard>

            <div className="grid gap-4 xl:grid-cols-3">
              <WidgetCard<Row[]>
                className="xl:col-span-2"
                title="Revenue versus expenditure"
                hint="Monthly, last 12 months, from the general ledger. The current month is partial."
                widget={data.revenue_vs_expenses}
              >
                {(rows) => (
                  <ChartWithTable
                    kind="line"
                    data={rows}
                    xKey="label"
                    xLabel="Month"
                    height={260}
                    series={[
                      { key: 'revenue', label: 'Revenue', format: 'currency' },
                      { key: 'expenses', label: 'Expenditure', format: 'currency' },
                    ]}
                  />
                )}
              </WidgetCard>

              <WidgetCard<Row[]>
                title="AI Business Insights"
                hint="Rule-computed statements with their numbers. Computed from live records, not written by a language model."
                widget={data.insights}
              >
                {(items) =>
                  items.length === 0 ? (
                    <p className="text-sm text-fg-3">No insight applies to what your role may see.</p>
                  ) : (
                    <ul className="space-y-2" data-testid="insights">
                      {items.map((insight) => (
                        <li key={insight.key}>
                          <Link to={insight.link} className="group flex items-start gap-2 rounded-md border border-line px-2.5 py-2 transition-colors hover:border-violet/40 hover:bg-violet-soft/40">
                            <Lightbulb className={cx('mt-0.5 h-4 w-4 shrink-0', insight.tone === 'warning' ? 'text-warn' : insight.tone === 'action' ? 'text-accent' : 'text-violet')} aria-hidden />
                            <span className="min-w-0 flex-1 text-sm text-fg">{insight.text}</span>
                            <ArrowRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-fg-3 group-hover:text-violet" aria-label="Open the records" />
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )
                }
              </WidgetCard>
            </div>

            <div className="grid gap-4 xl:grid-cols-2">
              <WidgetCard<Row[]> title="Department performance" hint="Headcount, projects, task discipline (last 90 days) and budget use this quarter." widget={data.department_performance} actions={<Link to="/operations" className="text-xs font-medium text-accent-text hover:underline">Operations</Link>}>
                {(rows) => (
                  <div className="scroll-thin -mx-1 overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-line text-left text-xs text-fg-3">
                          <th className="px-1 py-1.5 font-medium">Department</th>
                          <th className="px-1 py-1.5 text-right font-medium">People</th>
                          <th className="px-1 py-1.5 text-right font-medium">Projects</th>
                          <th className="px-1 py-1.5 text-right font-medium">Overdue tasks</th>
                          <th className="px-1 py-1.5 text-right font-medium">On time</th>
                          <th className="w-[28%] px-1 py-1.5 font-medium">Budget used</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r) => (
                          <tr key={r.department_id} className="border-b border-line/70 last:border-0">
                            <td className="px-1 py-1.5 text-fg">{r.department}</td>
                            <td className="nums px-1 py-1.5 text-right">{r.headcount}</td>
                            <td className="nums px-1 py-1.5 text-right">
                              {r.active_projects}
                              {r.delayed_projects > 0 ? <span className="ml-1 text-xs text-danger">{r.delayed_projects} delayed</span> : null}
                            </td>
                            <td className={cx('nums px-1 py-1.5 text-right', r.overdue_tasks > 0 && 'text-danger')}>{r.overdue_tasks}</td>
                            <td className="nums px-1 py-1.5 text-right">{percent(r.task_on_time_rate, 0)}</td>
                            <td className="px-1 py-1.5">
                              {r.budget_visible && r.budget_used_pct !== null ? (
                                <div className="flex items-center gap-2">
                                  <Meter value={r.budget_used_pct} tone={r.budget_used_pct > 100 ? 'danger' : r.budget_used_pct > 85 ? 'warn' : 'info'} />
                                  <span className="nums w-10 shrink-0 text-right text-xs text-fg-2">{percent(r.budget_used_pct, 0)}</span>
                                </div>
                              ) : (
                                <span className="text-xs text-fg-3">Restricted</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </WidgetCard>

              <WidgetCard<Row>
                title="Procurement spending"
                hint="Committed spend: approved, issued and received purchase orders."
                widget={data.procurement_spending}
                actions={<Link to="/procurement?view=spend" className="text-xs font-medium text-accent-text hover:underline">Spend analysis</Link>}
              >
                {(d) => (
                  <div>
                    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                      <span className="nums text-lg font-semibold text-fg">{money(d.spend)}</span>
                      {d.change_pct !== null && d.change_pct !== undefined ? (
                        <span className={cx('nums inline-flex items-center gap-0.5 text-sm font-medium', d.change_pct > 0 ? 'text-danger' : 'text-ok')}>
                          {d.change_pct > 0 ? <ArrowUpRight className="h-3.5 w-3.5" aria-hidden /> : <ArrowDownRight className="h-3.5 w-3.5" aria-hidden />}
                          {signedPercent(d.change_pct)}
                        </span>
                      ) : null}
                      <span className="text-xs text-fg-3">
                        against {money(d.previous_spend)} in the previous period, {d.orders} {d.orders === 1 ? 'order' : 'orders'}
                      </span>
                    </div>
                    <div className="mt-3 grid gap-4 sm:grid-cols-2">
                      <div>
                        <div className="mb-1.5 text-xs font-medium text-fg-3">By supplier</div>
                        <BarList format="currency" items={(d.by_supplier as Row[]).slice(0, 5).map((s) => ({ key: s.supplier_id, label: s.supplier, value: s.spend }))} />
                      </div>
                      <div>
                        <div className="mb-1.5 text-xs font-medium text-fg-3">By category</div>
                        <BarList format="currency" tone="violet" items={(d.by_category as Row[]).slice(0, 5).map((s) => ({ key: s.category, label: toLabel(s.category), value: s.spend }))} />
                      </div>
                    </div>
                  </div>
                )}
              </WidgetCard>
            </div>

            <div className="grid gap-4 xl:grid-cols-3">
              <WidgetCard<Row> title="Workforce distribution" hint="Active employees by department and location." widget={data.workforce_distribution} actions={<Link to="/hr" className="text-xs font-medium text-accent-text hover:underline">Directory</Link>}>
                {(d) => (
                  <div>
                    <BarList items={(d.by_department as Row[]).map((r) => ({ key: r.department_id, label: r.department, value: r.headcount }))} />
                    <div className="mt-3 flex flex-wrap gap-1.5 border-t border-line pt-2">
                      {(d.by_location as Row[]).map((l) => (
                        <Badge key={l.location}>
                          {l.location} <span className="nums font-semibold">{l.headcount}</span>
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
              </WidgetCard>

              <WidgetCard<Row> className="xl:col-span-2" title="Outstanding invoices" hint="Open balances by how long they are past due." widget={data.outstanding_invoices}>
                {(d) => <Ageing data={d} />}
              </WidgetCard>
            </div>

            <div className="grid gap-4 xl:grid-cols-2">
              <WidgetCard<Row[]> title="Operational alerts" hint="Conditions in the records that need attention." widget={data.alerts}>
                {(items) =>
                  items.length === 0 ? (
                    <p className="text-sm text-fg-3">No alerts.</p>
                  ) : (
                    <ul className="divide-y divide-line/70">
                      {items.map((alert, i) => (
                        <li key={i}>
                          <Link to={alert.link} className="flex items-start gap-2.5 py-2 hover:bg-sunken/60">
                            <span className="mt-0.5 shrink-0">{SEVERITY_ICON[alert.severity] ?? SEVERITY_ICON.info}</span>
                            <span className="min-w-0 flex-1">
                              <span className="block text-sm font-medium text-fg">{alert.title}</span>
                              <span className="block text-xs text-fg-2">{alert.detail}</span>
                            </span>
                            <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-fg-3" aria-hidden />
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )
                }
              </WidgetCard>

              <WidgetCard<Row[]> title="Recent company activity" hint="From the audit log, limited to what your role may read." widget={data.recent_activity} actions={<Link to="/audit" className="text-xs font-medium text-accent-text hover:underline">Audit log</Link>}>
                {(items) =>
                  items.length === 0 ? (
                    <p className="text-sm text-fg-3">No recent activity.</p>
                  ) : (
                    <ul className="divide-y divide-line/70">
                      {items.slice(0, 10).map((entry, i) => (
                        <li key={i} className="flex items-start gap-2.5 py-1.5 text-sm">
                          <span className="nums w-[92px] shrink-0 text-xs leading-5 text-fg-3">{dateTime(entry.timestamp).replace(/ \d{4},/, ',')}</span>
                          <span className="min-w-0 flex-1">
                            <span className="font-medium text-fg">{entry.user ?? 'System'}</span> <span className="text-fg-2">{toLabel(String(entry.action).split('.').slice(1).join(' ') || entry.action).toLowerCase()}</span>
                            {entry.record_label ? <span className="text-fg-2"> {entry.record_label}</span> : null}
                            <span className="ml-1.5 inline-flex gap-1 align-middle">
                              <StatusBadge status={entry.result} />
                              {entry.channel === 'agent' ? <Badge tone="violet">Agent</Badge> : null}
                            </span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )
                }
              </WidgetCard>
            </div>
          </>
        )}
      </PageBody>
    </div>
  )
}
