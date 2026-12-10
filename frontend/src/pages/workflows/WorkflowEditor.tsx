import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { addEdge, Background, Controls, Handle, MarkerType, Position, ReactFlow, useEdgesState, useNodesState, type Connection, type Edge, type Node, type NodeProps } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { CheckCircle2, CircleStop, GitBranch, Play, Plus, Save, ShieldCheck, Trash2, Zap } from 'lucide-react'
import { api } from '../../api/client'
import type { Graph, Row, Workflow, WorkflowRun } from '../../api/types'
import { label as toLabel } from '../../lib/format'
import { useOptions } from '../../state/session'
import { ErrorBanner, useWrite } from '../../components/Outcome'
import { ConfirmDialog, Dialog } from '../../components/overlays'
import { Badge, Button, Checkbox, Field, Input, Note, Select, Textarea, cx } from '../../components/ui'

export interface Catalogue {
  node_types: { type: string; label: string; description: string }[]
  actions: { key: string; label: string; description: string; type: string; subject: string | null }[]
  events: { event: string; label: string; subject: string }[]
  subjects: { key: string; label: string }[]
  categories: string[]
  operators: string[]
  templates: { key: string; name: string; description: string; category: string; trigger_event: string | null; graph: Graph }[]
}

interface NodeData extends Record<string, unknown> {
  type: string
  label: string
  event?: string | null
  subject?: string | null
  action?: string | null
  config?: Record<string, unknown>
  readOnly?: boolean
}

type FlowNode = Node<NodeData>

const TYPE_STYLE: Record<string, { ring: string; chip: string; icon: typeof Zap }> = {
  trigger: { ring: 'border-accent/60', chip: 'bg-accent-soft text-accent-text', icon: Zap },
  action: { ring: 'border-line-strong', chip: 'bg-sunken text-fg-2', icon: Play },
  condition: { ring: 'border-warn/60', chip: 'bg-warn-soft text-warn', icon: GitBranch },
  approval: { ring: 'border-violet/60', chip: 'bg-violet-soft text-violet-text', icon: ShieldCheck },
  end: { ring: 'border-ok/60', chip: 'bg-ok-soft text-ok', icon: CircleStop },
}

function StepNode({ data, selected }: NodeProps<FlowNode>) {
  const style = TYPE_STYLE[data.type] ?? TYPE_STYLE.action
  const Icon = style.icon
  const detail = data.type === 'trigger' ? (data.event ? data.event : 'Manual start') : data.type === 'condition' ? `${data.config?.field ?? '?'} ${data.config?.op ?? ''} ${data.config?.value ?? ''}` : (data.action ?? '')
  return (
    <div className={cx('w-[190px] rounded-lg border bg-panel px-3 py-2 shadow-card', style.ring, selected && 'ring-2 ring-accent/40')}>
      {data.type !== 'trigger' ? <Handle type="target" position={Position.Left} /> : null}
      <div className="flex items-center gap-1.5">
        <span className={cx('inline-flex items-center gap-1 rounded px-1.5 py-px text-2xs font-semibold', style.chip)}>
          <Icon className="h-3 w-3" aria-hidden />
          {toLabel(data.type)}
        </span>
      </div>
      <div className="mt-1 text-sm font-medium leading-snug text-fg">{data.label}</div>
      {detail ? <div className="mt-0.5 truncate font-mono text-2xs text-fg-3">{detail}</div> : null}
      {data.type === 'condition' ? (
        <>
          <Handle type="source" id="true" position={Position.Right} style={{ top: '35%' }} />
          <Handle type="source" id="false" position={Position.Right} style={{ top: '75%' }} />
          <span className="absolute -right-1 top-[18%] translate-x-full text-2xs text-ok">true</span>
          <span className="absolute -right-1 top-[60%] translate-x-full text-2xs text-danger">false</span>
        </>
      ) : data.type !== 'end' ? (
        <Handle type="source" position={Position.Right} />
      ) : null}
    </div>
  )
}

const nodeTypes = { step: StepNode }

function PaletteItem({ icon, label, title, action, onClick }: { icon: ReactNode; label: string; title?: string; action?: string; onClick: () => void }) {
  return (
    <button type="button" title={title} data-action={action} onClick={onClick} className="flex min-h-7 items-center gap-1.5 rounded-md border border-line-strong bg-panel px-2 py-1 text-left text-xs font-medium leading-snug text-fg hover:bg-sunken">
      {icon}
      <span className="min-w-0">{label}</span>
    </button>
  )
}

export function toFlow(graph: Graph, readOnly: boolean): { nodes: FlowNode[]; edges: Edge[] } {
  const nodes = (graph.nodes as Row[]).map<FlowNode>((n, index) => ({
    id: String(n.id),
    type: 'step',
    position: { x: Number(n.position?.x ?? 40 + index * 230), y: Number(n.position?.y ?? 120) },
    data: { type: String(n.type), label: String(n.label ?? n.type), event: n.event ?? null, subject: n.subject ?? null, action: n.action ?? null, config: (n.config ?? {}) as Record<string, unknown>, readOnly },
  }))
  const edges = (graph.edges as Row[]).map<Edge>((e) => ({
    id: String(e.id ?? `${e.source}-${e.target}`),
    source: String(e.source),
    target: String(e.target),
    sourceHandle: e.condition ? String(e.condition) : undefined,
    label: e.condition ? String(e.condition) : undefined,
    markerEnd: { type: MarkerType.ArrowClosed },
    data: { condition: e.condition ?? null },
  }))
  return { nodes, edges }
}

export function fromFlow(nodes: FlowNode[], edges: Edge[]): Graph {
  return {
    nodes: nodes.map((n) => {
      const out: Row = { id: n.id, type: n.data.type, label: n.data.label, position: { x: Math.round(n.position.x), y: Math.round(n.position.y) } }
      if (n.data.type === 'trigger') {
        if (n.data.event) out.event = n.data.event
        if (n.data.subject) out.subject = n.data.subject
      }
      if (n.data.type === 'action' || n.data.type === 'approval') {
        out.action = n.data.action
        out.config = n.data.config ?? {}
      }
      if (n.data.type === 'condition') out.config = n.data.config ?? {}
      return out
    }),
    edges: edges.map((e) => {
      const condition = (e.data as Row | undefined)?.condition ?? e.sourceHandle ?? null
      const out: Row = { id: e.id, source: e.source, target: e.target }
      if (condition) out.condition = condition
      return out
    }),
  }
}

function RunDialog({ workflow, onClose, onRun }: { workflow: Workflow; onClose: () => void; onRun: (run: WorkflowRun) => void }) {
  const [record, setRecord] = useState('')
  const write = useWrite<void, WorkflowRun>(() => api.post<WorkflowRun>(`/api/workflows/${workflow.id}/run`, { record: record.trim() || undefined }), { silent: true, onSuccess: onRun })
  return (
    <Dialog
      title={`Run "${workflow.name}"`}
      description={workflow.subject_label ? `This workflow works on one ${workflow.subject_label.toLowerCase()}.` : 'This workflow does not need a record.'}
      onClose={onClose}
      width={480}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon={<Play className="h-3.5 w-3.5" />} loading={write.isPending} disabled={Boolean(workflow.subject) && !record.trim()} onClick={() => write.mutate()} data-testid="workflow-run-confirm">
            Run now
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {workflow.subject ? (
          <Field label={`${workflow.subject_label ?? 'Record'} (number or id)`} required hint="For example the number shown in its list, such as an invoice or requisition number.">
            <Input value={record} onChange={(e) => setRecord(e.target.value)} aria-label="Record to run on" autoFocus />
          </Field>
        ) : null}
        <Note tone="info">The run acts with your permissions. An approval step waits for a real decision in the Approval Center; the workflow cannot decide it.</Note>
        {write.error ? <ErrorBanner error={write.error} /> : null}
      </div>
    </Dialog>
  )
}

export function WorkflowEditor({ workflow, template, catalogue, onRun }: { workflow: Workflow | null; template: Catalogue['templates'][number] | null; catalogue: Catalogue; onRun: (run: WorkflowRun) => void }) {
  const navigate = useNavigate()
  const options = useOptions()
  const canManage = workflow ? workflow.can_manage : true
  const initial = useMemo(() => toFlow((workflow?.graph ?? template?.graph ?? { nodes: [{ id: 'trigger', type: 'trigger', label: 'Manual start', position: { x: 40, y: 120 } }, { id: 'end', type: 'end', label: 'Done', position: { x: 320, y: 120 } }], edges: [{ id: 'trigger-end', source: 'trigger', target: 'end' }] }) as Graph, !canManage), [workflow, template, canManage])
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>(initial.nodes)
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges)
  const [name, setName] = useState(workflow?.name ?? (template ? template.name : 'New workflow'))
  const [description, setDescription] = useState(workflow?.description ?? template?.description ?? '')
  const [category, setCategory] = useState(workflow?.category ?? template?.category ?? 'general')
  const [active, setActive] = useState(workflow?.active ?? false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [dirty, setDirty] = useState(!workflow)
  const [checked, setChecked] = useState<boolean | null>(null)
  const [dialog, setDialog] = useState<'run' | 'delete' | null>(null)
  const selected = nodes.find((n) => n.id === selectedId) ?? null

  const touch = () => {
    setDirty(true)
    setChecked(null)
  }
  const onConnect = useCallback(
    (connection: Connection) => {
      const source = nodes.find((n) => n.id === connection.source)
      const condition = source?.data.type === 'condition' ? (connection.sourceHandle ?? 'true') : null
      setEdges((list) => addEdge({ ...connection, id: `${connection.source}-${connection.target}${condition ? `-${condition}` : ''}`, label: condition ?? undefined, markerEnd: { type: MarkerType.ArrowClosed }, data: { condition } }, list))
      touch()
    },
    [nodes, setEdges],
  )
  const patch = (id: string, data: Partial<NodeData>) => {
    setNodes((list) => list.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...data } } : n)))
    touch()
  }
  const addNode = (type: string, extra: Partial<NodeData> = {}) => {
    const id = `${type}_${Math.random().toString(36).slice(2, 7)}`
    const maxX = nodes.reduce((m, n) => Math.max(m, n.position.x), 0)
    const typeLabel = catalogue.node_types.find((t) => t.type === type)?.label ?? toLabel(type)
    setNodes((list) => [...list, { id, type: 'step', position: { x: maxX + 230, y: 260 }, data: { type, label: typeLabel, config: type === 'condition' ? { field: '', op: catalogue.operators[0] ?? '==', value: '' } : {}, ...extra } }])
    setSelectedId(id)
    touch()
  }
  const removeNode = (id: string) => {
    setNodes((list) => list.filter((n) => n.id !== id))
    setEdges((list) => list.filter((e) => e.source !== id && e.target !== id))
    setSelectedId(null)
    touch()
  }

  const graph = () => fromFlow(nodes, edges)
  // Open on the start of the flow at a readable size; the fit-view control shows the whole graph.
  const [firstNodes] = useState(() => [...nodes].sort((x, y) => x.position.x - y.position.x).slice(0, 4).map((n) => ({ id: n.id })))
  const validate = useWrite<void, { valid: boolean; graph: Graph }>(() => api.post('/api/workflows/validate', graph()), { silent: true, onSuccess: (r) => setChecked(r.valid) })
  const save = useWrite<void, Workflow>(
    () => {
      const body = { name: name.trim(), description: description.trim() || null, category, graph: graph(), active }
      return workflow ? api.patch<Workflow>(`/api/workflows/${workflow.id}`, body) : api.post<Workflow>('/api/workflows', { ...body, template_key: template?.key })
    },
    {
      success: (w) => `Workflow "${w.name}" saved`,
      successBody: (w) => (w.active ? 'It is active and reacts to its trigger.' : 'It is saved as inactive: it does not react to events until you activate it.'),
      onSuccess: (w) => {
        setDirty(false)
        if (!workflow) navigate(`/workflows/${w.id}`, { replace: true })
      },
    },
  )
  const remove = useWrite<void, unknown>(() => api.delete(`/api/workflows/${workflow?.id}`), { success: 'Workflow deleted', onSuccess: () => navigate('/workflows', { replace: true }) })

  const actionOptions = (type: string) => catalogue.actions.filter((a) => a.type === type).map((a) => ({ value: a.key, label: a.label }))
  const selectedAction = selected ? catalogue.actions.find((a) => a.key === selected.data.action) : null

  return (
    <div className="flex h-[calc(100vh-13.5rem)] min-h-[520px] flex-col" data-testid="workflow-editor">
      <div className="flex flex-wrap items-end gap-2 border-b border-line bg-panel px-4 py-2.5">
        <Field label="Name" className="w-full xs:w-64">
          <Input value={name} disabled={!canManage} onChange={(e) => { setName(e.target.value); touch() }} aria-label="Workflow name" />
        </Field>
        <Field label="Category" className="w-36">
          <Select value={category} disabled={!canManage} onChange={(e) => { setCategory(e.target.value); touch() }} options={catalogue.categories.map((c) => ({ value: c, label: toLabel(c) }))} />
        </Field>
        <div className="flex h-8 items-center">
          <Checkbox checked={active} disabled={!canManage} onChange={(v) => { setActive(v); touch() }} label="Active" />
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {checked === true ? <Badge tone="ok"><CheckCircle2 className="h-3 w-3" /> Graph is valid</Badge> : null}
          {dirty && canManage ? <Badge tone="warn">Unsaved changes</Badge> : null}
          {canManage ? (
            <>
              <Button loading={validate.isPending} onClick={() => validate.mutate()} data-testid="workflow-validate">
                Validate
              </Button>
              <Button variant="primary" icon={<Save className="h-3.5 w-3.5" />} loading={save.isPending} disabled={!name.trim() || (!dirty && Boolean(workflow))} onClick={() => save.mutate()} data-testid="workflow-save">
                {workflow ? 'Save' : 'Create workflow'}
              </Button>
            </>
          ) : null}
          {workflow ? (
            <Button icon={<Play className="h-3.5 w-3.5" />} disabled={!workflow.can_run || dirty} title={!workflow.can_run ? 'Your role cannot run workflows of this category' : dirty ? 'Save the changes first' : undefined} onClick={() => setDialog('run')} data-testid="workflow-run">
              Run
            </Button>
          ) : null}
          {workflow && canManage ? (
            <Button variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setDialog('delete')}>
              Delete
            </Button>
          ) : null}
        </div>
      </div>
      {validate.error || save.error ? <ErrorBanner error={validate.error ?? save.error} className="mx-4 mt-2" /> : null}
      {!canManage ? <Note tone="info" className="mx-4 mt-2">You can view this workflow{workflow?.can_run ? ' and run it' : ''}. Only an administrator can change it.</Note> : null}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {canManage ? (
          <aside className="scroll-thin max-h-44 shrink-0 overflow-y-auto border-b border-line bg-panel p-3 lg:max-h-none lg:w-60 lg:border-b-0 lg:border-r" aria-label="Step palette" data-testid="workflow-palette">
            <div className="mb-1.5 text-xs font-medium text-fg-3">Add a step</div>
            <div className="flex flex-wrap gap-1.5 lg:flex-col">
              <PaletteItem icon={<GitBranch className="h-3.5 w-3.5 shrink-0 text-warn" />} label="Condition" onClick={() => addNode('condition', { label: 'Condition' })} />
              <PaletteItem icon={<CircleStop className="h-3.5 w-3.5 shrink-0 text-ok" />} label="End" onClick={() => addNode('end', { label: 'Done' })} />
            </div>
            <div className="mb-1.5 mt-3 text-xs font-medium text-fg-3">Approvals</div>
            <div className="flex flex-wrap gap-1.5 lg:flex-col">
              {catalogue.actions.filter((a) => a.type === 'approval').map((a) => (
                <PaletteItem key={a.key} action={a.key} title={a.description} icon={<ShieldCheck className="h-3.5 w-3.5 shrink-0 text-violet" />} label={a.label} onClick={() => addNode('approval', { label: a.label, action: a.key })} />
              ))}
            </div>
            <div className="mb-1.5 mt-3 text-xs font-medium text-fg-3">Actions</div>
            <div className="flex flex-wrap gap-1.5 lg:flex-col">
              {catalogue.actions.filter((a) => a.type === 'action').map((a) => (
                <PaletteItem key={a.key} action={a.key} title={a.description} icon={<Plus className="h-3.5 w-3.5 shrink-0 text-fg-3" />} label={a.label} onClick={() => addNode('action', { label: a.label, action: a.key })} />
              ))}
            </div>
          </aside>
        ) : null}
        <div className="relative min-h-[280px] flex-1 bg-bg" data-testid="workflow-canvas">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(changes) => {
              onNodesChange(changes)
              if (changes.some((c) => c.type === 'position' || c.type === 'remove')) touch()
            }}
            onEdgesChange={(changes) => {
              onEdgesChange(changes)
              if (changes.some((c) => c.type === 'remove')) touch()
            }}
            onConnect={onConnect}
            onNodeClick={(_, node) => setSelectedId(node.id)}
            onPaneClick={() => setSelectedId(null)}
            nodesDraggable={canManage}
            nodesConnectable={canManage}
            elementsSelectable
            deleteKeyCode={canManage ? ['Backspace', 'Delete'] : null}
            fitView
            fitViewOptions={{ padding: 0.15, maxZoom: 1, minZoom: 0.75, nodes: firstNodes }}
            minZoom={0.3}
          >
            <Background gap={20} color="rgb(var(--line-strong))" />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <aside className="scroll-thin max-h-64 shrink-0 overflow-y-auto border-t border-line bg-panel p-3 lg:max-h-none lg:w-72 lg:border-l lg:border-t-0" aria-label="Step settings" data-testid="workflow-inspector">
          {selected ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-fg-3">{toLabel(selected.data.type)} step</span>
                {canManage && selected.data.type !== 'trigger' ? (
                  <Button size="sm" variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => removeNode(selected.id)}>
                    Remove
                  </Button>
                ) : null}
              </div>
              <Field label="Label">
                <Input value={selected.data.label} disabled={!canManage} onChange={(e) => patch(selected.id, { label: e.target.value })} />
              </Field>
              {selected.data.type === 'trigger' ? (
                <>
                  <Field label="Starts when" hint="Manual start runs only when someone presses Run.">
                    <Select
                      value={selected.data.event ?? ''}
                      disabled={!canManage}
                      placeholder="Manual start"
                      options={catalogue.events.map((e) => ({ value: e.event, label: e.label }))}
                      onChange={(e) => {
                        const event = catalogue.events.find((x) => x.event === e.target.value)
                        patch(selected.id, { event: event?.event ?? null, subject: event?.subject ?? selected.data.subject ?? null, label: event?.label ?? 'Manual start' })
                      }}
                    />
                  </Field>
                  <Field label="Works on">
                    <Select value={selected.data.subject ?? ''} disabled={!canManage || Boolean(selected.data.event)} placeholder="No record" options={catalogue.subjects.map((s) => ({ value: s.key, label: s.label }))} onChange={(e) => patch(selected.id, { subject: e.target.value || null })} />
                  </Field>
                </>
              ) : null}
              {selected.data.type === 'action' || selected.data.type === 'approval' ? (
                <>
                  <Field label={selected.data.type === 'approval' ? 'Approval' : 'Action'} hint={selectedAction?.description}>
                    <Select value={selected.data.action ?? ''} disabled={!canManage} placeholder="Choose" options={actionOptions(selected.data.type)} onChange={(e) => patch(selected.id, { action: e.target.value, label: catalogue.actions.find((a) => a.key === e.target.value)?.label ?? selected.data.label })} />
                  </Field>
                  {selected.data.action === 'notify.role' ? (
                    <>
                      <Field label="Role to notify">
                        <Select value={String(selected.data.config?.role ?? '')} disabled={!canManage} placeholder="Choose" options={options.roles} onChange={(e) => patch(selected.id, { config: { ...selected.data.config, role: e.target.value } })} />
                      </Field>
                      <Field label="Notification title">
                        <Input value={String(selected.data.config?.title ?? '')} disabled={!canManage} onChange={(e) => patch(selected.id, { config: { ...selected.data.config, title: e.target.value } })} />
                      </Field>
                    </>
                  ) : Object.keys(selected.data.config ?? {}).length > 0 ? (
                    Object.entries(selected.data.config ?? {}).map(([key, value]) => (
                      <Field key={key} label={toLabel(key)}>
                        <Input value={String(value ?? '')} disabled={!canManage} onChange={(e) => patch(selected.id, { config: { ...selected.data.config, [key]: e.target.value } })} />
                      </Field>
                    ))
                  ) : null}
                  {selected.data.type === 'approval' ? <p className="text-xs text-fg-3">The run pauses here until the request is decided in the Approval Center. The workflow cannot approve it.</p> : null}
                </>
              ) : null}
              {selected.data.type === 'condition' ? (
                <>
                  <Field label="Field" hint="A value produced by an earlier step, for example score.">
                    <Input value={String(selected.data.config?.field ?? '')} disabled={!canManage} onChange={(e) => patch(selected.id, { config: { ...selected.data.config, field: e.target.value } })} />
                  </Field>
                  <div className="grid grid-cols-2 gap-2">
                    <Field label="Operator">
                      <Select value={String(selected.data.config?.op ?? '')} disabled={!canManage} options={catalogue.operators.map((o) => ({ value: o, label: o }))} onChange={(e) => patch(selected.id, { config: { ...selected.data.config, op: e.target.value } })} />
                    </Field>
                    <Field label="Value">
                      <Input
                        value={String(selected.data.config?.value ?? '')}
                        disabled={!canManage}
                        onChange={(e) => {
                          const raw = e.target.value
                          const n = Number(raw)
                          patch(selected.id, { config: { ...selected.data.config, value: raw.trim() !== '' && !Number.isNaN(n) ? n : raw } })
                        }}
                      />
                    </Field>
                  </div>
                  <p className="text-xs text-fg-3">Connect the upper handle for the true branch and the lower one for the false branch.</p>
                </>
              ) : null}
            </div>
          ) : (
            <div className="space-y-3">
              <Field label="Description">
                <Textarea value={description} disabled={!canManage} rows={4} onChange={(e) => { setDescription(e.target.value); touch() }} />
              </Field>
              <p className="text-xs text-fg-3">{canManage ? 'Select a step to edit it. Drag from a handle on the right of a step to the left of another to connect them; select a connection and press Delete to remove it.' : 'Select a step to see its settings.'}</p>
              <ul className="space-y-1 text-xs text-fg-2">
                {catalogue.node_types.map((t) => (
                  <li key={t.type}>
                    <span className="font-medium text-fg">{t.label}:</span> {t.description}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
      </div>
      {dialog === 'run' && workflow ? (
        <RunDialog
          workflow={workflow}
          onClose={() => setDialog(null)}
          onRun={(run) => {
            setDialog(null)
            onRun(run)
          }}
        />
      ) : null}
      {dialog === 'delete' && workflow ? <ConfirmDialog title={`Delete "${workflow.name}"?`} body={<>{remove.error ? <ErrorBanner error={remove.error} className="mb-2" /> : null}The workflow is removed. Its run history stays in the log.</>} confirmLabel="Delete workflow" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDialog(null)} /> : null}
    </div>
  )
}
