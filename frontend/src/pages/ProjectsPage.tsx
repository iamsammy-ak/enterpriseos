import { useState } from 'react'
import { Link, Navigate, Route, Routes, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Check, Diamond, Pencil, Plus } from 'lucide-react'
import { api } from '../api/client'
import type { Allocations, Employee, Page, Project, ProjectList, Row, Task } from '../api/types'
import { date, label as toLabel, money, number, percent } from '../lib/format'
import { useAgentRecord } from '../state/dock'
import { useOptions, useSession } from '../state/session'
import { AskAboutRecord } from '../agent/AgentDock'
import { DataTable, ResourceTable, type Column, type FilterDef } from '../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined } from '../components/FormDialog'
import { ModulePage, UnknownTab, useModuleTabs } from '../components/Module'
import { ErrorBanner, useWrite } from '../components/Outcome'
import { EmptyState, QueryView } from '../components/states'
import { Avatar, Badge, Button, Card, CardHeader, Facts, LocalTabs, Meter, Note, PageBody, Select, SimulatedBadge, Stat, StatusBadge, cx } from '../components/ui'

const PRIORITIES = ['low', 'medium', 'high'].map((value) => ({ value, label: toLabel(value) }))
const HEALTHS = ['on_track', 'at_risk', 'delayed', 'planned', 'completed']
const PROJECT_STATUSES = ['planned', 'in_progress', 'on_hold', 'completed', 'cancelled'].map((value) => ({ value, label: toLabel(value) }))

function healthTone(health: string): 'ok' | 'warn' | 'danger' | 'info' {
  return health === 'delayed' ? 'danger' : health === 'at_risk' ? 'warn' : health === 'on_track' || health === 'completed' ? 'ok' : 'info'
}

function useAssignees(enabled: boolean) {
  const query = useQuery({ queryKey: ['/api/hr/employees', 'options'], queryFn: () => api.get<Page<Employee>>('/api/hr/employees', { page_size: 500, sort: 'name' }), staleTime: 5 * 60_000, enabled })
  return (query.data?.items ?? []).map((e) => ({ value: e.id, label: `${e.name}${e.department ? ` (${e.department})` : ''}` }))
}

/* ---------- tasks ---------- */

function TaskForm({ task, projectId, onClose }: { task?: Task; projectId?: string; onClose: () => void }) {
  const options = useOptions()
  const projects = useQuery({ queryKey: ['/api/projects', {}], queryFn: () => api.get<ProjectList>('/api/projects'), staleTime: 60_000 })
  const assignees = useAssignees(true)
  const write = useWrite<Record<string, string>, Task>(
    (v) => {
      const body = {
        title: v.title,
        assignee_id: textOrUndefined(v.assignee_id),
        due_date: textOrUndefined(v.due_date),
        priority: v.priority || 'medium',
        description: textOrUndefined(v.description),
        estimate_hours: numberOrUndefined(v.estimate_hours),
      }
      if (task) return api.patch<Task>(`/api/tasks/${task.id}`, { ...body, status: v.status || undefined, blocked_reason: v.status === 'blocked' ? textOrUndefined(v.blocked_reason) : undefined })
      return api.post<Task>('/api/tasks', { ...body, project_id: textOrUndefined(v.project_id) })
    },
    { success: (t) => (task ? `Task ${t.number} updated` : `Task ${t.number} created`), successBody: (t) => `${t.title}. Status: ${toLabel(t.status).toLowerCase()}.`, onSuccess: onClose },
  )
  return (
    <FormDialog
      title={task ? `Edit task ${task.number}` : 'New task'}
      fields={[
        { name: 'title', label: 'Title', required: true, wide: true },
        ...(task ? [] : [{ name: 'project_id', label: 'Project', type: 'select' as const, options: (projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name })), placeholder: 'No project' }]),
        { name: 'assignee_id', label: 'Assignee', type: 'select', options: assignees, placeholder: 'Me' },
        { name: 'due_date', label: 'Due date', type: 'date' },
        { name: 'priority', label: 'Priority', type: 'select', options: PRIORITIES, placeholder: 'Medium' },
        { name: 'estimate_hours', label: 'Estimate (hours)', type: 'number', min: 0 },
        ...(task ? [{ name: 'status', label: 'Status', type: 'select' as const, options: options.taskStatuses }, { name: 'blocked_reason', label: 'Blocked because', wide: true, required: true, when: (v: Record<string, string>) => v.status === 'blocked' }] : []),
        { name: 'description', label: 'Description', type: 'textarea' },
      ]}
      initial={
        task
          ? { title: task.title, assignee_id: task.assignee_id ?? '', due_date: task.due_date ?? '', priority: task.priority ?? 'medium', estimate_hours: String(task.estimate_hours ?? ''), status: task.status, blocked_reason: task.blocked_reason ?? '', description: task.description ?? '' }
          : { project_id: projectId ?? '', priority: 'medium' }
      }
      submitLabel={task ? 'Save changes' : 'Create task'}
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function TaskCard({ task, onEdit, onMove, moving }: { task: Task; onEdit?: () => void; onMove?: (status: string) => void; moving?: boolean }) {
  const options = useOptions()
  return (
    <li className={cx('rounded-md border bg-panel p-2.5 shadow-card', task.overdue ? 'border-danger/40' : 'border-line')} data-testid="task-card" data-status={task.status}>
      <div className="flex items-start justify-between gap-2">
        <span className="font-mono text-2xs text-fg-3">{task.number}</span>
        <span className="flex items-center gap-1">
          {task.simulated ? <SimulatedBadge /> : null}
          {task.priority === 'high' ? <Badge tone="warn">High priority</Badge> : null}
        </span>
      </div>
      <div className="mt-0.5 text-sm font-medium leading-snug text-fg">{task.title}</div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-2">
        {task.assignee ? (
          <span className="flex items-center gap-1">
            <Avatar name={task.assignee} size={18} />
            {task.assignee}
          </span>
        ) : (
          <span className="text-fg-3">Unassigned</span>
        )}
        {task.due_date ? <span className={cx('whitespace-nowrap', task.overdue && 'font-medium text-danger')}>{task.overdue ? `${task.days_overdue} days overdue` : `Due ${date(task.due_date)}`}</span> : null}
      </div>
      {task.status === 'blocked' && (task.blocked_reason || task.blocked_by_number) ? (
        <div className="mt-1.5 rounded border border-danger/20 bg-danger-soft px-1.5 py-1 text-xs text-fg">
          {task.blocked_reason ?? `Blocked by ${task.blocked_by_number}`}
        </div>
      ) : null}
      {onMove || onEdit ? (
        <div className="mt-2 flex items-center gap-1.5">
          {onMove ? (
            <Select aria-label={`Status of ${task.number}`} className="h-7 w-auto flex-1 text-xs" value={task.status} disabled={moving} onChange={(e) => onMove(e.target.value)} options={options.taskStatuses.filter((s) => s.value !== 'blocked' || task.status === 'blocked')} />
          ) : null}
          {onEdit ? (
            <Button size="sm" icon={<Pencil className="h-3 w-3" />} onClick={onEdit}>
              Edit
            </Button>
          ) : null}
        </div>
      ) : null}
    </li>
  )
}

export function TaskBoard({ tasks, canEdit }: { tasks: Task[]; canEdit: (task: Task) => boolean }) {
  const options = useOptions()
  const [editing, setEditing] = useState<Task | null>(null)
  const move = useWrite<{ id: string; status: string }, Task>(({ id, status }) => api.patch<Task>(`/api/tasks/${id}`, { status }), { success: (t) => `Task ${t.number} moved to ${toLabel(t.status).toLowerCase()}` })
  const columns = options.taskStatuses.length > 0 ? options.taskStatuses : ['todo', 'in_progress', 'blocked', 'done'].map((value) => ({ value, label: toLabel(value) }))
  return (
    <>
      {move.error ? <ErrorBanner error={move.error} className="mb-3" /> : null}
      <div className="scroll-thin grid auto-cols-[minmax(240px,1fr)] grid-flow-col gap-3 overflow-x-auto pb-1" data-testid="task-board">
        {columns.map((column) => {
          const list = tasks.filter((t) => t.status === column.value)
          return (
            <section key={column.value} className="flex min-h-[8rem] flex-col rounded-lg border border-line bg-bg/70" aria-label={column.label}>
              <header className="flex items-center justify-between border-b border-line px-3 py-2">
                <StatusBadge status={column.value} text={column.label} />
                <span className="nums text-xs text-fg-3">{list.length}</span>
              </header>
              <ul className="scroll-thin max-h-[34rem] flex-1 space-y-2 overflow-y-auto p-2">
                {list.length === 0 ? <li className="px-1 py-3 text-center text-xs text-fg-3">No task</li> : null}
                {list.map((task) => {
                  const editable = canEdit(task)
                  return (
                    <TaskCard
                      key={task.id}
                      task={task}
                      moving={move.isPending && move.variables?.id === task.id}
                      onEdit={editable ? () => setEditing(task) : undefined}
                      onMove={
                        editable
                          ? (status) => {
                              if (status === 'blocked') setEditing({ ...task, status: 'blocked' })
                              else if (status !== task.status) move.mutate({ id: task.id, status })
                            }
                          : undefined
                      }
                    />
                  )
                })}
              </ul>
            </section>
          )
        })}
      </div>
      {editing ? <TaskForm task={editing} onClose={() => setEditing(null)} /> : null}
    </>
  )
}

function TasksTab() {
  const options = useOptions()
  const { session } = useSession()
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Task | null>(null)
  const projects = useQuery({ queryKey: ['/api/projects', {}], queryFn: () => api.get<ProjectList>('/api/projects'), staleTime: 60_000 })
  const columns: Column<Task>[] = [
    { key: 'number', header: 'Task', sortable: true, render: (r) => <span className="whitespace-nowrap font-mono text-xs text-fg">{r.number}</span> },
    { key: 'title', header: 'Title', render: (r) => <span className="block min-w-[12rem] font-medium text-fg">{r.title}{r.simulated ? <span className="ml-1.5"><SimulatedBadge /></span> : null}</span> },
    { key: 'project', header: 'Project', sortable: true, hideOnMobile: true, render: (r) => (r.project_id ? <Link className="text-accent-text hover:underline" to={`/projects/${r.project_id}`} onClick={(e) => e.stopPropagation()}>{r.project}</Link> : '–') },
    { key: 'assignee', header: 'Assignee', sortable: true, hideOnMobile: true },
    { key: 'priority', header: 'Priority', sortable: true, hideOnMobile: true, render: (r) => toLabel(r.priority) },
    { key: 'due_date', header: 'Due', sortable: true, render: (r) => <span className={cx('whitespace-nowrap', r.overdue && 'font-medium text-danger')}>{date(r.due_date)}{r.overdue ? ` (${r.days_overdue} days)` : ''}</span> },
    { key: 'status', header: 'Status', sortable: true, format: 'status' },
  ]
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number or title' },
    { key: 'status', label: 'Status', type: 'select', options: options.taskStatuses },
    { key: 'project_id', label: 'Project', type: 'select', options: (projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name })) },
    { key: 'mine', label: 'Mine only', type: 'toggle' },
    { key: 'overdue', label: 'Overdue only', type: 'toggle' },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<Task>
          path="/api/tasks"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          passthrough={['assignee_id', 'due_within_days']}
          defaultSort={{ key: 'due_date', order: 'asc' }}
          exportPath="/api/tasks/export"
          onRowClick={(r) => setEditing(r)}
          summary={(page) => ((page as unknown as Row).scope ? String((page as unknown as Row).scope) : `Tasks you are allowed to see. Signed in as ${session.user.name}.`)}
          toolbar={
            <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
              New task
            </Button>
          }
        />
      </Card>
      {adding ? <TaskForm onClose={() => setAdding(false)} /> : null}
      {editing ? <TaskForm task={editing} onClose={() => setEditing(null)} /> : null}
    </PageBody>
  )
}

/* ---------- allocation ---------- */

function AllocationBars({ people }: { people: Row[] }) {
  if (people.length === 0) return <EmptyState compact title="Nobody is allocated" body="No allocation matches." />
  return (
    <ul className="divide-y divide-line" data-testid="allocation">
      {people.map((person) => {
        const total = Number(person.total_percent ?? 0)
        return (
          <li key={String(person.employee_id)} className="grid grid-cols-1 gap-x-4 gap-y-1 px-4 py-2.5 md:grid-cols-[minmax(0,14rem)_1fr_5rem] md:items-center">
            <div className="min-w-0">
              <div className="truncate text-sm font-medium text-fg">{String(person.employee)}</div>
              <div className="truncate text-xs text-fg-3">
                {String(person.title ?? '')}
                {person.department ? ` · ${person.department}` : ''}
              </div>
            </div>
            <div>
              <div className="relative flex h-3 overflow-hidden rounded-full bg-sunken" role="img" aria-label={`${total}% allocated`}>
                {((person.projects ?? []) as Row[]).map((p, i) => (
                  <span key={String(p.project_id)} title={`${p.project}: ${p.percent}%`} className={cx('h-full border-r border-panel last:border-r-0', person.over_allocated ? (i % 2 ? 'bg-danger/70' : 'bg-danger') : i % 2 ? 'bg-accent/60' : 'bg-accent')} style={{ width: `${(Number(p.percent) / Math.max(100, total)) * 100}%` }} />
                ))}
                {total > 100 ? <span className="absolute inset-y-0 w-px bg-fg" style={{ left: `${(100 / total) * 100}%` }} title="100%" /> : null}
              </div>
              <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-fg-2">
                {((person.projects ?? []) as Row[]).map((p) => (
                  <Link key={String(p.project_id)} to={`/projects/${p.project_id}`} className="hover:text-accent-text hover:underline">
                    {String(p.project)} <span className="nums text-fg-3">{String(p.percent)}%</span>
                  </Link>
                ))}
              </div>
            </div>
            <div className="md:text-right">
              <span className={cx('nums text-sm font-semibold', person.over_allocated ? 'text-danger' : 'text-fg')}>{number(total)}%</span>
              {person.over_allocated ? <div className="text-xs text-danger">Over-allocated</div> : null}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function AllocationTab() {
  const [overOnly, setOverOnly] = useState(false)
  const query = useQuery({ queryKey: ['/api/projects/allocations', overOnly], queryFn: () => api.get<Allocations>('/api/projects/allocations', { over_allocated_only: overOnly || undefined }) })
  return (
    <PageBody>
      <Card pad={false}>
        <CardHeader
          className="p-4 pb-3"
          title="Resource allocation"
          hint={query.data ? `${query.data.people.length} people on projects; ${query.data.over_allocated} allocated above 100%.` : 'Share of each person committed to projects.'}
          actions={
            <button type="button" aria-pressed={overOnly} onClick={() => setOverOnly(!overOnly)} className={cx('h-8 rounded-md border px-2.5 text-sm', overOnly ? 'border-accent bg-accent-soft text-accent-text' : 'border-line-strong bg-panel text-fg-2 hover:bg-sunken')}>
              Over-allocated only
            </button>
          }
        />
        <QueryView query={query}>{(a) => <div className="border-t border-line"><AllocationBars people={a.people as Row[]} /></div>}</QueryView>
      </Card>
    </PageBody>
  )
}

/* ---------- project list ---------- */

function ProjectsTab() {
  const options = useOptions()
  const [params, setParams] = useSearchParams()
  const health = params.get('health') ?? ''
  const department = params.get('department_id') ?? ''
  const mine = params.get('mine') === '1' || params.get('mine') === 'true'
  const query = useQuery({
    queryKey: ['/api/projects', { health, department, mine }],
    queryFn: () => api.get<ProjectList>('/api/projects', { health: health || undefined, department_id: department || undefined, mine: mine || undefined }),
  })
  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  // Links from the agent and the dashboard that mean the task or allocation views.
  if (params.get('view') === 'allocation') return <Navigate to="/projects/allocation" replace />
  if (params.get('overdue') || params.get('task_status')) {
    const next = new URLSearchParams()
    if (mine) next.set('mine', 'true')
    if (params.get('overdue')) next.set('overdue', 'true')
    if (params.get('task_status')) next.set('status', String(params.get('task_status')))
    return <Navigate to={{ pathname: '/projects/tasks', search: next.toString() }} replace />
  }
  return (
    <PageBody>
      <QueryView query={query} rows={6}>
        {(data) => {
          const by = data.by_health as Record<string, number>
          return (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <LocalTabs
                  className="flex-1 border-b-0"
                  value={health}
                  onChange={(v) => setParam('health', v)}
                  tabs={[{ value: '', label: 'All' }, ...HEALTHS.filter((h) => by[h] !== undefined || h === health).map((h) => ({ value: h, label: toLabel(h), count: by[h] ?? 0 }))]}
                />
                <Select aria-label="Department" className="w-auto" value={department} onChange={(e) => setParam('department_id', e.target.value)} options={options.departments} placeholder="Department: all" />
                <button type="button" aria-pressed={mine} onClick={() => setParam('mine', mine ? '' : '1')} className={cx('h-8 rounded-md border px-2.5 text-sm', mine ? 'border-accent bg-accent-soft text-accent-text' : 'border-line-strong bg-panel text-fg-2 hover:bg-sunken')}>
                  Mine only
                </button>
              </div>
              {data.items.length === 0 ? (
                <Card>
                  <EmptyState title="No project matches" body="Change the health, department or ownership filter." />
                </Card>
              ) : (
                <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
                  {data.items.map((p) => (
                    <Link key={p.id} to={`/projects/${p.id}`} className="flex flex-col rounded-lg border border-line bg-panel p-4 shadow-card transition-colors hover:border-accent/50" data-testid="project-card">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-mono text-2xs text-fg-3">{p.code}</div>
                          <div className="text-sm font-semibold text-fg">{p.name}</div>
                        </div>
                        <span className="flex shrink-0 items-center gap-1">
                          {p.simulated ? <SimulatedBadge /> : null}
                          <StatusBadge status={p.health} />
                        </span>
                      </div>
                      <div className="mt-0.5 text-xs text-fg-2">
                        {p.department} · led by {p.lead ?? 'nobody'}
                      </div>
                      <div className="mt-3 flex items-center gap-2">
                        <Meter value={p.progress_pct} tone={healthTone(p.health)} />
                        <span className="nums shrink-0 text-xs text-fg-2">{p.progress_pct}%</span>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-fg-3">
                        <span>
                          {p.tasks_done} of {p.tasks_total} tasks done
                        </span>
                        {p.tasks_overdue ? <span className="text-danger">{p.tasks_overdue} overdue</span> : null}
                        {p.tasks_blocked ? <span className="text-warn">{p.tasks_blocked} blocked</span> : null}
                      </div>
                      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 border-t border-line pt-2 text-xs text-fg-2">
                        <span>
                          Ends {date(p.end_date)}
                          {p.days_late ? <span className="ml-1 text-danger">{p.days_late} days late</span> : null}
                        </span>
                        <span>{p.financials_visible && p.budget_used_pct !== null && p.budget_used_pct !== undefined ? `${percent(p.budget_used_pct)} of budget used` : p.financials_visible ? '' : 'Budget restricted'}</span>
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </>
          )
        }}
      </QueryView>
    </PageBody>
  )
}

/* ---------- project detail ---------- */

function ProjectUpdateForm({ project, onClose }: { project: Project; onClose: () => void }) {
  const write = useWrite<Record<string, string>, Project>(
    (v) => api.patch<Project>(`/api/projects/${project.id}`, { status: textOrUndefined(v.status), forecast_end_date: textOrUndefined(v.forecast_end_date), actual_cost: numberOrUndefined(v.actual_cost), note: textOrUndefined(v.note) }),
    { success: (p) => `Project ${p.name} updated`, successBody: (p) => `Health is now ${toLabel(p.health).toLowerCase()}.`, onSuccess: onClose },
  )
  return (
    <FormDialog
      title={`Update ${project.name}`}
      description="Health is computed by the server from the dates, the tasks and the last update."
      fields={[
        { name: 'status', label: 'Status', type: 'select', options: PROJECT_STATUSES },
        { name: 'forecast_end_date', label: 'Forecast end', type: 'date' },
        ...(project.financials_visible ? [{ name: 'actual_cost', label: 'Actual cost to date (EUR)', type: 'number' as const, min: 0 }] : []),
        { name: 'note', label: 'Status note', type: 'textarea', required: true },
      ]}
      initial={{ status: project.status, forecast_end_date: project.forecast_end_date ?? '', actual_cost: project.actual_cost === null || project.actual_cost === undefined ? '' : String(project.actual_cost) }}
      submitLabel="Save update"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function ProjectDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { session } = useSession()
  const query = useQuery({ queryKey: ['/api/projects', id], queryFn: () => api.get<Project>(`/api/projects/${id}`) })
  const project = query.data
  const [dialog, setDialog] = useState<'update' | 'task' | null>(null)
  const [section, setSection] = useState<'board' | 'milestones' | 'allocation'>('board')
  useAgentRecord(project ? { record_type: 'project', record_id: project.id, label: project.name } : null)
  return (
    <PageBody>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" icon={<ArrowLeft className="h-3.5 w-3.5" />} onClick={() => navigate('/projects')}>
          All projects
        </Button>
        {project ? (
          <div className="flex flex-wrap gap-2">
            <AskAboutRecord />
            <Button icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setDialog('task')}>
              New task
            </Button>
            {project.can_manage ? (
              <Button variant="primary" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setDialog('update')}>
                Update status
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
      <QueryView query={query} rows={8}>
        {(p) => {
          const tasks = (p.tasks ?? []) as unknown as Task[]
          const milestones = (p.milestones ?? []) as Row[]
          const allocations = (p.allocations ?? []) as Row[]
          return (
            <div className="space-y-4" data-testid="project-detail">
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-mono text-xs text-fg-3">{p.code}</div>
                    <h2 className="text-lg font-semibold tracking-tight text-fg">{p.name}</h2>
                    {p.description ? <p className="mt-0.5 max-w-[80ch] text-sm text-fg-2">{p.description}</p> : null}
                  </div>
                  <span className="flex items-center gap-1.5">
                    {p.simulated ? <SimulatedBadge /> : null}
                    <StatusBadge status={p.status} />
                    <StatusBadge status={p.health} />
                  </span>
                </div>
                <div className="mt-3 flex items-center gap-3">
                  <Meter value={p.progress_pct} tone={healthTone(p.health)} />
                  <span className="nums shrink-0 text-sm font-medium text-fg">{p.progress_pct}% complete</span>
                </div>
                <div className="mt-4">
                  <Facts
                    columns={3}
                    items={[
                      { label: 'Department', value: p.department ?? '–' },
                      { label: 'Lead', value: p.lead ?? '–' },
                      { label: 'Sponsor', value: p.sponsor ?? '–' },
                      { label: 'Start', value: date(p.start_date) },
                      { label: 'Planned end', value: date(p.end_date) },
                      { label: 'Forecast end', value: p.forecast_end_date ? <span className={p.days_late ? 'text-danger' : ''}>{date(p.forecast_end_date)}{p.days_late ? ` (${p.days_late} days late)` : ''}</span> : '–' },
                      ...(p.financials_visible
                        ? [
                            { label: 'Budget', value: <span className="nums">{money(p.budget)}</span> },
                            { label: 'Actual cost', value: <span className={cx('nums', p.over_budget && 'text-danger')}>{money(p.actual_cost)}</span> },
                            { label: 'Budget used', value: p.budget_used_pct === null || p.budget_used_pct === undefined ? '–' : percent(p.budget_used_pct) },
                          ]
                        : [{ label: 'Budget', value: <span className="text-fg-3">Restricted for your role</span> }]),
                    ]}
                  />
                </div>
                {p.last_update_note ? (
                  <Note tone={p.stale ? 'warn' : 'info'} className="mt-4">
                    <span className="font-medium">Last update{p.last_update_at ? `, ${date(p.last_update_at)}` : ''}:</span> {p.last_update_note}
                    {p.stale ? ` No update for ${p.days_since_update} days.` : ''}
                  </Note>
                ) : null}
              </Card>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Tasks" value={number(p.tasks_total)} detail={`${p.tasks_done} done, ${p.tasks_open} open`} />
                <Stat label="Overdue" value={number(p.tasks_overdue)} tone={p.tasks_overdue ? 'danger' : undefined} />
                <Stat label="Blocked" value={number(p.tasks_blocked)} tone={p.tasks_blocked ? 'warn' : undefined} />
                <Stat label="Milestones" value={number(milestones.length)} detail={`${milestones.filter((m) => m.status === 'done').length} reached, ${milestones.filter((m) => m.missed).length} missed`} />
              </div>
              <Card pad={false}>
                <LocalTabs
                  className="px-2"
                  value={section}
                  onChange={setSection}
                  tabs={[
                    { value: 'board', label: 'Task board', count: tasks.length },
                    { value: 'milestones', label: 'Milestones', count: milestones.length },
                    { value: 'allocation', label: 'Allocation', count: allocations.length },
                  ]}
                />
                <div className="p-4">
                  {section === 'board' ? (
                    tasks.length === 0 ? (
                      <EmptyState compact title="No tasks visible" body={p.tasks_scope ? `You see ${p.tasks_scope}.` : 'This project has no tasks yet.'} />
                    ) : (
                      <>
                        {p.tasks_scope ? <p className="mb-3 text-xs text-fg-3">Showing {p.tasks_scope}.</p> : null}
                        <TaskBoard tasks={tasks} canEdit={(t) => Boolean(p.can_manage) || t.assignee_id === session.user.employee_id} />
                      </>
                    )
                  ) : null}
                  {section === 'milestones' ? (
                    milestones.length === 0 ? (
                      <EmptyState compact title="No milestones" />
                    ) : (
                      <ol data-testid="milestones">
                        {milestones.map((m, i) => (
                          <li key={String(m.id)} className="relative flex gap-3 pb-4 last:pb-0">
                            {i < milestones.length - 1 ? <span className="absolute left-[11px] top-6 h-[calc(100%-20px)] w-px bg-line-strong" aria-hidden /> : null}
                            <span className={cx('relative z-[1] flex h-6 w-6 shrink-0 items-center justify-center rounded-full border', m.status === 'done' ? 'border-ok bg-ok text-white' : m.missed ? 'border-danger bg-danger-soft text-danger' : 'border-line-strong bg-panel text-fg-3')}>
                              {m.status === 'done' ? <Check className="h-3.5 w-3.5" /> : <Diamond className="h-3 w-3" />}
                            </span>
                            <div className="min-w-0 text-sm">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-medium text-fg">{String(m.name)}</span>
                                <StatusBadge status={String(m.status)} />
                                {m.missed ? <Badge tone="danger">Missed</Badge> : null}
                              </div>
                              <div className="text-xs text-fg-2">
                                Due {date(m.due_date)}
                                {m.completed_date ? `, reached ${date(m.completed_date)}` : ''}
                              </div>
                            </div>
                          </li>
                        ))}
                      </ol>
                    )
                  ) : null}
                  {section === 'allocation' ? (
                    allocations.length === 0 ? (
                      <EmptyState compact title="Nobody is allocated to this project" />
                    ) : (
                      <DataTable<Row>
                        dense
                        rows={allocations}
                        rowKey={(r) => String(r.id)}
                        columns={[
                          { key: 'employee', header: 'Person', render: (r) => <span className="font-medium text-fg">{String(r.employee)}</span> },
                          { key: 'title', header: 'Role', hideOnMobile: true },
                          { key: 'percent', header: 'On this project', align: 'right', render: (r) => `${number(r.percent)}%` },
                          { key: 'total_percent', header: 'Across all projects', align: 'right', render: (r) => <span className={r.over_allocated ? 'font-semibold text-danger' : ''}>{number(r.total_percent)}%{r.over_allocated ? ' over-allocated' : ''}</span> },
                          { key: 'start_date', header: 'From', format: 'date', hideOnMobile: true },
                          { key: 'end_date', header: 'Until', format: 'date', hideOnMobile: true },
                        ]}
                      />
                    )
                  ) : null}
                </div>
              </Card>
            </div>
          )
        }}
      </QueryView>
      {dialog === 'update' && project ? <ProjectUpdateForm project={project} onClose={() => setDialog(null)} /> : null}
      {dialog === 'task' && project ? <TaskForm projectId={project.id} onClose={() => setDialog(null)} /> : null}
    </PageBody>
  )
}

export default function ProjectsPage() {
  const { tabs } = useModuleTabs([
    { to: '/projects', label: 'Projects', end: true },
    { to: '/projects/tasks', label: 'Tasks' },
    { to: '/projects/allocation', label: 'Allocation' },
  ])
  return (
    <ModulePage title="Projects" description="Project health, tasks, milestones and who is committed where." module="projects" tabs={tabs}>
      <Routes>
        <Route index element={<ProjectsTab />} />
        <Route path="tasks" element={<TasksTab />} />
        <Route path="allocation" element={<AllocationTab />} />
        <Route path=":id" element={<ProjectDetail />} />
        <Route path="*" element={<UnknownTab to="/projects" label="Projects" />} />
      </Routes>
    </ModulePage>
  )
}
