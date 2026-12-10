import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Download } from 'lucide-react'
import { api, downloadUrl } from '../api/client'
import type { Bottlenecks, DepartmentPerformance, OpsKpis, Project, Row, WeeklyReport } from '../api/types'
import { date, label as toLabel, money, number, percent } from '../lib/format'
import { DataTable } from '../components/DataTable'
import { ModulePage } from '../components/Module'
import { EmptyState, QueryView } from '../components/states'
import { Badge, Card, CardHeader, LocalTabs, Meter, Note, PageBody, Stat, StatusBadge, cx } from '../components/ui'

const SEVERITY_TONE: Record<string, 'danger' | 'warn' | 'neutral'> = { high: 'danger', medium: 'warn', low: 'neutral' }

function Findings({ findings }: { findings: Row[] }) {
  if (findings.length === 0) return <EmptyState compact title="No bottleneck found" body="Nothing is overdue, blocked or waiting too long right now." />
  return (
    <ul className="divide-y divide-line" data-testid="bottlenecks">
      {findings.map((f, i) => (
        <li key={i} className="flex items-start gap-3 px-4 py-2.5">
          <AlertTriangle className={cx('mt-0.5 h-4 w-4 shrink-0', f.severity === 'high' ? 'text-danger' : f.severity === 'medium' ? 'text-warn' : 'text-fg-3')} aria-hidden />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm">
              {f.link ? (
                <Link to={String(f.link)} className="font-medium text-fg hover:text-accent-text hover:underline">
                  {String(f.title)}
                </Link>
              ) : (
                <span className="font-medium text-fg">{String(f.title)}</span>
              )}
              <Badge tone={SEVERITY_TONE[String(f.severity)] ?? 'neutral'}>{toLabel(f.severity)} severity</Badge>
            </div>
            {f.detail ? <div className="text-xs text-fg-2">{String(f.detail)}</div> : null}
          </div>
        </li>
      ))}
    </ul>
  )
}

export default function OperationsPage() {
  const [params] = useSearchParams()
  const [severity, setSeverity] = useState<'all' | 'high' | 'medium' | 'low'>('all')
  const kpis = useQuery({ queryKey: ['/api/operations/kpis'], queryFn: () => api.get<OpsKpis>('/api/operations/kpis') })
  const departments = useQuery({ queryKey: ['/api/operations/department-performance'], queryFn: () => api.get<DepartmentPerformance>('/api/operations/department-performance') })
  const bottlenecks = useQuery({ queryKey: ['/api/operations/bottlenecks'], queryFn: () => api.get<Bottlenecks>('/api/operations/bottlenecks') })
  const delayed = useQuery({ queryKey: ['/api/operations/delayed-projects'], queryFn: () => api.get<{ delayed: Project[]; stale: Project[]; active: number }>('/api/operations/delayed-projects') })
  const weekly = useQuery({ queryKey: ['/api/operations/weekly-report'], queryFn: () => api.get<WeeklyReport>('/api/operations/weekly-report') })
  const anchor = useRef<HTMLDivElement>(null)
  const view = params.get('view')
  useEffect(() => {
    if (view === 'bottlenecks' && bottlenecks.data) anchor.current?.scrollIntoView({ block: 'start' })
  }, [view, bottlenecks.data])
  return (
    <ModulePage title="Operations" description="Delivery reliability, task flow, approval cycle time and where work is stuck across the company." module="operations">
      <PageBody>
        <QueryView query={kpis} rows={3}>
          {(data) => {
            const k = data as OpsKpis & Row
            return (
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
                <Stat label={`On-time delivery, ${k.window_days} days`} value={k.on_time_delivery_rate === null || k.on_time_delivery_rate === undefined ? '–' : percent(k.on_time_delivery_rate)} detail={k.deliveries_judged !== undefined ? `${k.deliveries_on_time} of ${k.deliveries_judged} deliveries; ${k.deliveries_overdue} overdue now` : undefined} tone={Number(k.on_time_delivery_rate ?? 100) < 80 ? 'danger' : undefined} to="/procurement/deliveries" />
                <Stat label="Overdue tasks" value={number(k.overdue_tasks)} detail={k.open_tasks !== undefined ? `${k.open_tasks} open, ${k.blocked_tasks} blocked` : undefined} tone={k.overdue_tasks ? 'warn' : undefined} to="/projects/tasks?overdue=true" />
                <Stat label="Approval cycle time" value={k.approval_cycle_days === null || k.approval_cycle_days === undefined ? '–' : `${number(k.approval_cycle_days)} days`} detail={k.approvals_pending !== undefined ? `${k.approvals_decided} decided, ${k.approvals_pending} pending` : undefined} to="/approvals" />
                <Stat label="Active projects" value={number(k.projects_active)} detail={k.projects_on_track !== undefined ? `${k.projects_on_track} on track, ${k.projects_at_risk} at risk` : undefined} to="/projects" />
                <Stat label="Delayed projects" value={number(k.projects_delayed)} detail={k.projects_stale ? `${k.projects_stale} without a recent update` : undefined} tone={k.projects_delayed ? 'danger' : undefined} to="/projects?health=delayed" />
              </div>
            )
          }}
        </QueryView>

        <div className="grid gap-4 xl:grid-cols-5">
          <div ref={anchor} className="scroll-mt-4 xl:col-span-3">
            <Card pad={false}>
              <CardHeader className="p-4 pb-2" title="Operational bottlenecks" hint="Found by rules over tasks, deliveries, approvals and projects. Ordered by severity." />
              <QueryView query={bottlenecks}>
                {(b) => {
                  const by = b.by_severity as Record<string, number>
                  const list = (b.findings as Row[]).filter((f) => severity === 'all' || f.severity === severity)
                  return (
                    <>
                      <LocalTabs
                        className="px-2"
                        value={severity}
                        onChange={setSeverity}
                        tabs={[
                          { value: 'all', label: 'All', count: b.findings.length },
                          { value: 'high', label: 'High', count: by.high ?? 0 },
                          { value: 'medium', label: 'Medium', count: by.medium ?? 0 },
                          { value: 'low', label: 'Low', count: by.low ?? 0 },
                        ]}
                      />
                      <div className="scroll-thin max-h-[26rem] overflow-y-auto">
                        <Findings findings={list} />
                      </div>
                    </>
                  )
                }}
              </QueryView>
            </Card>
          </div>
          <Card pad={false} className="xl:col-span-2">
            <CardHeader className="p-4 pb-3" title="Delayed projects" hint="Forecast end after the planned end, or no update for a long time." />
            <QueryView query={delayed}>
              {(d) => {
                const list = [...d.delayed, ...d.stale.filter((s) => !d.delayed.some((x) => x.id === s.id))]
                return list.length === 0 ? (
                  <EmptyState compact title="No delayed project" body={`${d.active} active projects are on schedule.`} />
                ) : (
                  <ul className="divide-y divide-line border-t border-line">
                    {list.map((p) => (
                      <li key={p.id} className="px-4 py-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Link to={`/projects/${p.id}`} className="text-sm font-medium text-accent-text hover:underline">
                            {p.name}
                          </Link>
                          <span className="flex items-center gap-1.5">
                            <StatusBadge status={p.health} />
                            {p.days_late ? <span className="nums text-xs text-danger">{p.days_late} days late</span> : null}
                          </span>
                        </div>
                        <div className="mt-0.5 text-xs text-fg-2">
                          {p.department} · led by {p.lead ?? 'nobody'} · planned {date(p.end_date)}
                          {p.forecast_end_date ? `, forecast ${date(p.forecast_end_date)}` : ''}
                        </div>
                        <div className="mt-1.5 flex items-center gap-2">
                          <Meter value={p.progress_pct} tone={p.health === 'delayed' ? 'danger' : 'warn'} />
                          <span className="nums shrink-0 text-xs text-fg-3">{p.progress_pct}%</span>
                        </div>
                        {p.stale ? <div className="mt-1 text-xs text-warn">No update for {p.days_since_update} days.</div> : null}
                      </li>
                    ))}
                  </ul>
                )
              }}
            </QueryView>
          </Card>
        </div>

        <Card pad={false}>
          <CardHeader className="p-4 pb-3" title="Department performance" hint={departments.data?.note} />
          <QueryView query={departments}>
            {(d) => (
              <DataTable<Row>
                rows={d.departments as Row[]}
                rowKey={(r) => String(r.department_id)}
                columns={[
                  { key: 'department', header: 'Department', render: (r) => <span className="font-medium text-fg">{String(r.department)}</span> },
                  { key: 'headcount', header: 'Headcount', format: 'number', hideOnMobile: true },
                  { key: 'active_projects', header: 'Projects', align: 'right', render: (r) => <span>{number(r.active_projects)}{r.delayed_projects ? <span className="ml-1 text-xs text-danger">{r.delayed_projects} delayed</span> : null}</span> },
                  { key: 'open_tasks', header: 'Open tasks', align: 'right', render: (r) => <span>{number(r.open_tasks)}{r.overdue_tasks ? <span className="ml-1 text-xs text-warn">{r.overdue_tasks} overdue</span> : null}</span> },
                  { key: 'task_on_time_rate', header: 'Tasks on time', align: 'right', hideOnMobile: true, render: (r) => (r.task_on_time_rate === null || r.task_on_time_rate === undefined ? '–' : percent(r.task_on_time_rate)) },
                  { key: 'pending_approvals', header: 'Pending approvals', format: 'number', hideOnMobile: true },
                  {
                    key: 'budget_used_pct',
                    header: 'Budget used',
                    render: (r) =>
                      r.budget_visible === false ? (
                        <span className="text-xs text-fg-3">Restricted for your role</span>
                      ) : r.budget_used_pct === null || r.budget_used_pct === undefined ? (
                        '–'
                      ) : (
                        <span className="flex min-w-[9rem] items-center gap-2">
                          <Meter value={Number(r.budget_used_pct)} tone={Number(r.budget_used_pct) > 100 ? 'danger' : Number(r.budget_used_pct) > 90 ? 'warn' : 'info'} />
                          <span className="nums shrink-0 text-xs text-fg-2" title={`${money(r.actual)} of ${money(r.budget)}`}>
                            {percent(r.budget_used_pct)}
                          </span>
                        </span>
                      ),
                  },
                ]}
              />
            )}
          </QueryView>
        </Card>

        <Card>
          <CardHeader
            title={weekly.data?.title ?? 'Weekly operational report'}
            hint="Computed from the records of the last seven days."
            actions={
              <>
                <a href={downloadUrl('/api/operations/weekly-report', { format: 'md' })} download className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line-strong bg-panel px-2.5 text-xs font-medium text-fg hover:bg-sunken">
                  <Download className="h-3.5 w-3.5" aria-hidden />
                  Markdown
                </a>
                <a href={downloadUrl('/api/operations/weekly-report', { format: 'xlsx' })} download className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line-strong bg-panel px-2.5 text-xs font-medium text-fg hover:bg-sunken">
                  <Download className="h-3.5 w-3.5" aria-hidden />
                  Excel
                </a>
              </>
            }
          />
          <QueryView query={weekly} rows={3}>
            {(w) => {
              const t = w.tasks as Row
              const dl = w.deliveries as Row
              const ap = w.approvals as Row
              const pr = w.projects as Row
              return (
                <div className="mt-3 space-y-3">
                  <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                    <Stat label="Tasks completed" value={number(t.completed)} detail={`${t.created} created, ${t.due} due, ${t.overdue} overdue`} />
                    <Stat label="Deliveries received" value={number(dl.received)} detail={`${dl.received_late} late, ${dl.overdue} overdue`} />
                    <Stat label="Approvals decided" value={number(Number(ap.approved ?? 0) + Number(ap.rejected ?? 0))} detail={`${ap.submitted} submitted, ${ap.pending} pending`} />
                    <Stat label="Active projects" value={number(pr.active)} detail={Object.entries((pr.by_health ?? {}) as Record<string, number>).map(([k, v]) => `${v} ${toLabel(k).toLowerCase()}`).join(', ')} />
                  </div>
                  {((pr.updated_this_week ?? []) as Row[]).length > 0 ? (
                    <div>
                      <h3 className="mb-1 text-xs font-medium text-fg-3">Project updates this week</h3>
                      <ul className="space-y-1 text-sm">
                        {((pr.updated_this_week ?? []) as Row[]).map((p) => (
                          <li key={String(p.id)} className="flex flex-wrap items-baseline gap-x-2">
                            <Link to={`/projects/${p.id}`} className="font-medium text-accent-text hover:underline">
                              {String(p.name)}
                            </Link>
                            <StatusBadge status={String(p.health)} />
                            <span className="text-fg-2">{String(p.note ?? '')}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  <Note tone="info">The report covers {date(w.start)} to {date(w.end)}. The downloads contain the same figures.</Note>
                </div>
              )
            }}
          </QueryView>
        </Card>
      </PageBody>
    </ModulePage>
  )
}
