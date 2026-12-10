import { lazy, Suspense } from 'react'
import { Link, Navigate, Route, Routes, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Check, Clock, GitBranch, Loader2, Play, Plus, ShieldCheck, X } from 'lucide-react'
import { api } from '../../api/client'
import type { Row, Workflow, WorkflowRun } from '../../api/types'
import { dateTime, duration, label as toLabel, number } from '../../lib/format'
import { useAgentRecord } from '../../state/dock'
import { useSession } from '../../state/session'
import { ResourceTable, type Column } from '../../components/DataTable'
import { ModulePage, useModuleTabs } from '../../components/Module'
import { Drawer, DrawerSection } from '../../components/overlays'
import { EmptyState, LoadingBlock, QueryView } from '../../components/states'
import { Badge, Button, Card, Facts, Note, PageBody, SourceBadge, StatusBadge, cx } from '../../components/ui'
import type { Catalogue } from './WorkflowEditor'

const WorkflowEditor = lazy(() => import('./WorkflowEditor').then((m) => ({ default: m.WorkflowEditor })))

const RUN_STATUSES = ['completed', 'failed', 'waiting_approval', 'running'].map((value) => ({ value, label: toLabel(value) }))

function useCatalogue() {
  return useQuery({ queryKey: ['/api/workflows/catalogue'], queryFn: () => api.get<Catalogue>('/api/workflows/catalogue'), staleTime: 5 * 60_000 })
}

function useRunParam() {
  const [params, setParams] = useSearchParams()
  const set = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('run', id)
    else next.delete('run')
    setParams(next, { replace: true })
  }
  return [params.get('run'), set] as const
}

/* ---------- run detail ---------- */

interface RunStep {
  id: string
  position: number
  node_type: string
  label: string
  action: string | null
  status: string
  output: Record<string, unknown> | null
  error: string | null
  started_at: string
  duration_ms: number | null
}

export function StepTimeline({ steps }: { steps: RunStep[] }) {
  return (
    <ol data-testid="workflow-steps">
      {steps.map((step, i) => {
        const failed = step.status === 'failed'
        const waiting = step.status.startsWith('waiting')
        const done = step.status === 'completed'
        const output = Object.entries(step.output ?? {}).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object')
        return (
          <li key={step.id} className="relative flex gap-3 pb-3 last:pb-0" data-status={step.status}>
            {i < steps.length - 1 ? <span className="absolute left-[11px] top-6 h-[calc(100%-20px)] w-px bg-line-strong" aria-hidden /> : null}
            <span className={cx('relative z-[1] flex h-6 w-6 shrink-0 items-center justify-center rounded-full border', done ? 'border-ok bg-ok text-white' : failed ? 'border-danger bg-danger text-white' : waiting ? 'border-warn bg-warn-soft text-warn' : 'border-line-strong bg-panel text-fg-3')}>
              {done ? <Check className="h-3.5 w-3.5" /> : failed ? <X className="h-3.5 w-3.5" /> : waiting ? <Clock className="h-3.5 w-3.5" /> : step.status === 'running' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <span className="text-2xs font-semibold">{step.position}</span>}
            </span>
            <div className="min-w-0 flex-1 text-sm">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="font-medium text-fg">{step.label}</span>
                <StatusBadge status={step.status} />
                {step.duration_ms !== null && step.duration_ms !== undefined ? <span className="nums text-xs text-fg-3">{duration(step.duration_ms)}</span> : null}
              </div>
              <div className="text-xs text-fg-3">
                {toLabel(step.node_type)}
                {step.action ? <span className="ml-1 font-mono">{step.action}</span> : null}
              </div>
              {step.error ? (
                <div className="mt-1 flex items-start gap-1.5 rounded border border-danger/25 bg-danger-soft px-2 py-1 text-xs text-fg">
                  <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-danger" aria-hidden />
                  {step.error}
                </div>
              ) : null}
              {output.length > 0 ? (
                <div className="mt-1 text-xs text-fg-2">
                  {output.map(([key, value]) => (
                    <span key={key} className="mr-3 inline-block">
                      {toLabel(key)}: <span className="text-fg">{String(value)}</span>
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function RunDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['/api/workflows/runs', id], queryFn: () => api.get<WorkflowRun>(`/api/workflows/runs/${id}`) })
  const run = query.data
  useAgentRecord(run ? { record_type: 'workflow_run', record_id: run.id, label: `${run.workflow_name} run` } : null)
  return (
    <Drawer title={run ? run.workflow_name : 'Workflow run'} subtitle={run ? `Run ${run.id} · started ${dateTime(run.started_at)}` : undefined} badge={run ? <span className="flex gap-1"><StatusBadge status={run.status} /><SourceBadge row={run} /></span> : null} onClose={onClose} width={580}>
      <QueryView query={query}>
        {(r) => (
          <div className="space-y-4" data-testid="workflow-run" data-status={r.status}>
            <Note tone={r.status === 'failed' ? 'danger' : r.status === 'waiting_approval' ? 'warn' : r.status === 'completed' ? 'ok' : 'info'}>{r.summary}</Note>
            <Facts
              columns={3}
              items={[
                { label: 'Started by', value: r.started_by_name ?? r.started_by ?? '–' },
                { label: 'Trigger', value: r.trigger.startsWith('event:') ? `Event ${r.trigger.slice(6)}` : toLabel(r.trigger) },
                { label: 'Finished', value: r.finished_at ? dateTime(r.finished_at) : 'Not finished' },
                { label: 'Record', value: r.subject_label ? `${toLabel(r.subject_type)} ${r.subject_label}` : 'None' },
                { label: 'Category', value: toLabel(r.category) },
              ]}
            />
            {r.waiting_approval_id ? (
              <Link to={`/approvals?request=${r.waiting_approval_id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-accent-text hover:underline">
                <ShieldCheck className="h-4 w-4" aria-hidden />
                Open the approval request this run is waiting for
              </Link>
            ) : null}
            <DrawerSection title="Steps">
              {r.restricted ? (
                <p className="text-sm text-fg-3">The step details of this run are restricted for your role.</p>
              ) : (r.steps ?? []).length === 0 ? (
                <p className="text-sm text-fg-3">No step was recorded.</p>
              ) : (
                <StepTimeline steps={(r.steps ?? []) as unknown as RunStep[]} />
              )}
            </DrawerSection>
            <Link to={`/workflows/${r.workflow_id}`} className="inline-block text-sm font-medium text-accent-text hover:underline">
              Open the workflow
            </Link>
          </div>
        )}
      </QueryView>
    </Drawer>
  )
}

/* ---------- list ---------- */

function WorkflowList() {
  const navigate = useNavigate()
  const { can } = useSession()
  const [params] = useSearchParams()
  const workflows = useQuery({ queryKey: ['/api/workflows'], queryFn: () => api.get<Workflow[]>('/api/workflows') })
  const catalogue = useCatalogue()
  const manage = can('workflows.manage')
  if (params.get('view') === 'runs' || params.get('status')) {
    const next = new URLSearchParams(params)
    next.delete('view')
    return <Navigate to={{ pathname: '/workflows/runs', search: next.toString() }} replace />
  }
  return (
    <PageBody>
      <QueryView query={workflows} rows={6}>
        {(list) =>
          list.length === 0 ? (
            <EmptyState title="No workflows yet" body="Start from a template below." />
          ) : (
            <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
              {list.map((w) => (
                <Link key={w.id} to={`/workflows/${w.id}`} className="flex flex-col rounded-lg border border-line bg-panel p-4 shadow-card transition-colors hover:border-accent/50" data-testid="workflow-card" data-workflow={w.id}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-fg">{w.name}</div>
                      <div className="mt-0.5 text-xs text-fg-3">
                        {toLabel(w.category)} · {w.trigger_label}
                      </div>
                    </div>
                    <StatusBadge status={w.active ? 'active' : 'inactive'} />
                  </div>
                  <ol className="mt-3 flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-fg-2">
                    {w.steps.map((step, i) => (
                      <li key={i} className="flex items-center gap-1">
                        <span className="rounded border border-line bg-bg px-1.5 py-0.5">{step}</span>
                        {i < w.steps.length - 1 ? <span className="text-fg-3" aria-hidden>{'→'}</span> : null}
                      </li>
                    ))}
                  </ol>
                  <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line pt-2.5 text-xs text-fg-3">
                    <span>
                      <span className="nums font-medium text-fg">{number(w.run_count)}</span> runs
                    </span>
                    {w.waiting_count ? <span className="text-warn">{w.waiting_count} waiting for approval</span> : null}
                    {w.failed_count ? <span className="text-danger">{w.failed_count} failed</span> : null}
                    {w.last_run_at ? <span className="ml-auto">Last run {dateTime(w.last_run_at)}</span> : <span className="ml-auto">Never run</span>}
                  </div>
                </Link>
              ))}
            </div>
          )
        }
      </QueryView>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-fg">Templates</h2>
            <p className="mt-0.5 text-xs text-fg-3">{manage ? 'Start from a template and adapt it in the editor, or build one from an empty canvas.' : 'Only an administrator can create workflows. You can open the existing ones.'}</p>
          </div>
          {manage ? (
            <Button icon={<Plus className="h-3.5 w-3.5" />} onClick={() => navigate('/workflows/new')}>
              Blank workflow
            </Button>
          ) : null}
        </div>
        <QueryView query={catalogue} rows={3}>
          {(c) => (
            <div className="mt-3 grid gap-2.5 md:grid-cols-2 xl:grid-cols-3">
              {c.templates.map((t) => (
                <div key={t.key} className="flex flex-col rounded-md border border-line bg-bg p-3" data-testid="workflow-template" data-template={t.key}>
                  <div className="flex items-center gap-2">
                    <GitBranch className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
                    <span className="text-sm font-medium text-fg">{t.name}</span>
                    <Badge>{toLabel(t.category)}</Badge>
                  </div>
                  <p className="mt-1 flex-1 text-xs text-fg-2">{t.description}</p>
                  {manage ? (
                    <div className="mt-2">
                      <Button size="sm" onClick={() => navigate(`/workflows/new?template=${t.key}`)}>
                        Use template
                      </Button>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </QueryView>
      </Card>
    </PageBody>
  )
}

/* ---------- editor route ---------- */

function EditorRoute() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const [, setRun] = useRunParam()
  const isNew = id === 'new'
  const catalogue = useCatalogue()
  const workflow = useQuery({ queryKey: ['/api/workflows', id], queryFn: () => api.get<Workflow>(`/api/workflows/${id}`), enabled: !isNew })
  useAgentRecord(workflow.data ? { record_type: 'workflow', record_id: workflow.data.id, label: workflow.data.name } : null)
  const templateKey = params.get('template')
  return (
    <QueryView query={catalogue} rows={8}>
      {(c) =>
        isNew ? (
          <Suspense fallback={<LoadingBlock rows={8} />}>
            <WorkflowEditor key={`new-${templateKey}`} workflow={null} template={c.templates.find((t) => t.key === templateKey) ?? null} catalogue={c} onRun={(run) => setRun(run.id)} />
          </Suspense>
        ) : (
          <QueryView query={workflow} rows={8}>
            {(w) => (
              <Suspense fallback={<LoadingBlock rows={8} />}>
                <WorkflowEditor key={`${w.id}-${w.updated_at}`} workflow={w} template={null} catalogue={c} onRun={(run) => setRun(run.id)} />
                {(w.recent_runs ?? []).length > 0 ? (
                  <div className="border-t border-line bg-panel px-4 py-3">
                    <div className="mb-1.5 text-xs font-medium text-fg-3">Recent runs</div>
                    <ul className="flex flex-wrap gap-2">
                      {(w.recent_runs ?? []).slice(0, 8).map((r) => (
                        <li key={r.id}>
                          <button type="button" onClick={() => setRun(r.id)} className="flex items-center gap-1.5 rounded-md border border-line bg-bg px-2 py-1 text-xs hover:border-accent/50">
                            <StatusBadge status={r.status} />
                            <span className="text-fg-2">{r.subject_label ?? 'No record'}</span>
                            <span className="text-fg-3">{dateTime(r.started_at)}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </Suspense>
            )}
          </QueryView>
        )
      }
    </QueryView>
  )
}

/* ---------- runs ---------- */

function RunsTab() {
  const [, setRun] = useRunParam()
  const [params] = useSearchParams()
  const workflows = useQuery({ queryKey: ['/api/workflows'], queryFn: () => api.get<Workflow[]>('/api/workflows') })
  const columns: Column<WorkflowRun>[] = [
    { key: 'started_at', header: 'Started', render: (r) => <span className="whitespace-nowrap">{dateTime(r.started_at)}</span> },
    { key: 'workflow_name', header: 'Workflow', render: (r) => <span className="font-medium text-fg">{r.workflow_name}</span> },
    { key: 'subject_label', header: 'Record', render: (r) => r.subject_label ?? '–' },
    { key: 'trigger', header: 'Trigger', hideOnMobile: true, render: (r) => (r.trigger.startsWith('event:') ? <span className="font-mono text-xs">{r.trigger.slice(6)}</span> : toLabel(r.trigger)) },
    { key: 'started_by_name', header: 'Started by', hideOnMobile: true },
    { key: 'status', header: 'Status', render: (r) => <span className="flex flex-wrap gap-1"><StatusBadge status={r.status} /><SourceBadge row={r as Row} /></span> },
    { key: 'summary', header: 'Outcome', hideOnMobile: true, render: (r) => <span className={cx('line-clamp-2 block min-w-[14rem] max-w-[32rem] text-xs', r.status === 'failed' ? 'text-danger' : 'text-fg-2')}>{r.error ?? r.summary}</span> },
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <ResourceTable<WorkflowRun>
          path="/api/workflows/runs"
          columns={columns}
          rowKey={(r) => r.id}
          filters={[
            { key: 'status', label: 'Status', type: 'select', options: RUN_STATUSES },
            { key: 'workflow_id', label: 'Workflow', type: 'select', options: (workflows.data ?? []).map((w) => ({ value: w.id, label: w.name })) },
          ]}
          onRowClick={(r) => setRun(r.id)}
          selectedKey={params.get('run')}
          empty={<EmptyState compact title="No runs match" body="Runs appear when a workflow is triggered by an event or started by hand." icon={<Play className="h-4 w-4" />} />}
        />
      </Card>
    </PageBody>
  )
}

export default function WorkflowsPage() {
  const [runId, setRun] = useRunParam()
  const { tabs } = useModuleTabs([
    { to: '/workflows', label: 'Workflows', end: true },
    { to: '/workflows/runs', label: 'Run history' },
  ])
  return (
    <ModulePage title="Workflow Automation" description="Multi-step processes that react to business events. A workflow acts with the permissions of whoever started it and can never decide its own approval step." module="workflows" tabs={tabs}>
      <Routes>
        <Route index element={<WorkflowList />} />
        <Route path="runs" element={<RunsTab />} />
        <Route path=":id" element={<EditorRoute />} />
      </Routes>
      {runId ? <RunDrawer key={runId} id={runId} onClose={() => setRun(null)} /> : null}
    </ModulePage>
  )
}
