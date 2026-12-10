import { useState } from 'react'
import { Link, Route, Routes, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Check, Pencil, Undo2, X } from 'lucide-react'
import { api } from '../api/client'
import type { ActionOutcome, Approval, ApprovalCounts, Policy } from '../api/types'
import { byFormat, date, dateTime, label as toLabel, money } from '../lib/format'
import { useAgentRecord } from '../state/dock'
import { useOptions, useSession } from '../state/session'
import { AskAboutRecord } from '../agent/AgentDock'
import { ApprovalChain } from '../agent/blocks'
import { DataTable, ResourceTable, type Column, type FilterDef } from '../components/DataTable'
import { ModulePage, UnknownTab, useModuleTabs } from '../components/Module'
import { ErrorBanner, OutcomeBanner, useWrite } from '../components/Outcome'
import { Dialog, Drawer, DrawerSection } from '../components/overlays'
import { QueryView } from '../components/states'
import { Badge, Button, Card, Checkbox, Facts, Field, Input, LocalTabs, Note, PageBody, StatusBadge, Textarea } from '../components/ui'

const STATUSES = ['pending', 'approved', 'rejected', 'withdrawn'].map((value) => ({ value, label: toLabel(value) }))

/** Where the record behind a request lives. */
export function subjectLink(approval: Pick<Approval, 'subject_type' | 'subject_id' | 'request_type'>): string | null {
  const id = approval.subject_id
  switch (approval.subject_type) {
    case 'purchase_order':
      return id ? `/procurement/purchase-orders/${id}` : '/procurement/purchase-orders'
    case 'purchase_requisition':
      return id ? `/procurement/requisitions/${id}` : '/procurement/requisitions'
    case 'leave_request':
      return '/hr/leave'
    case 'expense':
      return '/finance/expenses'
    case 'budget':
      return '/finance/budgets'
    case 'employee':
      return id ? `/hr/employees/${id}` : '/hr'
    case 'invoice':
      return id ? `/finance/invoices/${id}` : '/finance/invoices'
    case 'policy':
    case 'approval_policy':
      return '/approvals/policies'
    default:
      return null
  }
}

function PayloadFacts({ payload }: { payload: Record<string, unknown> }) {
  const items = Object.entries(payload)
    .filter(([key, value]) => value !== null && value !== undefined && value !== '' && !key.endsWith('_id') && typeof value !== 'object')
    .map(([key, value]) => ({
      label: toLabel(key),
      value: typeof value === 'number' && /amount|salary|total|net|price/.test(key) ? money(value) : /date|_at$/.test(key) ? date(value) : typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value),
    }))
  const nested = Object.entries(payload).filter(([, value]) => value && typeof value === 'object')
  return (
    <>
      {items.length > 0 ? <Facts columns={2} items={items} /> : null}
      {nested.map(([key, value]) => (
        <div key={key} className="mt-2">
          <div className="text-xs text-fg-3">{toLabel(key)}</div>
          <pre className="scroll-thin mt-0.5 max-h-40 overflow-auto rounded-md border border-line bg-bg p-2 font-mono text-xs text-fg-2">{JSON.stringify(value, null, 2)}</pre>
        </div>
      ))}
    </>
  )
}

export function ApprovalDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['/api/approvals', id], queryFn: () => api.get<Approval>(`/api/approvals/${id}`) })
  const approval = query.data
  const [comment, setComment] = useState('')
  const [needComment, setNeedComment] = useState(false)
  useAgentRecord(approval ? { record_type: 'approval', record_id: approval.id, label: approval.number } : null)
  const decide = useWrite<'approve' | 'reject', Approval>((decision) => api.post<Approval>(`/api/approvals/${id}/decide`, { decision, comment: comment.trim() || undefined }), {
    success: (a) => (a.status === 'approved' ? `${a.number} approved` : a.status === 'rejected' ? `${a.number} rejected` : `${a.number}: your step is recorded`),
    successBody: (a) => (a.status === 'pending' && a.waiting_for && a.waiting_for.length > 0 ? `Now waiting for ${a.waiting_for.join(', ')}${a.waiting_for_role ? ` (${a.waiting_for_role})` : ''}.` : a.status === 'approved' ? 'The request is fully approved and its record was updated.' : undefined),
    onSuccess: () => setComment(''),
  })
  const withdraw = useWrite<void, Approval>(() => api.post<Approval>(`/api/approvals/${id}/withdraw`), { success: (a) => `${a.number} withdrawn` })
  const link = approval ? subjectLink(approval) : null
  return (
    <Drawer
      title={approval ? `${approval.number}` : 'Approval request'}
      subtitle={approval ? `${approval.type_label} · ${approval.title}` : undefined}
      badge={approval ? <StatusBadge status={approval.status} text={approval.auto_approved ? 'Approved automatically' : undefined} /> : null}
      onClose={onClose}
      width={620}
      footer={
        approval ? (
          <>
            <AskAboutRecord />
            {approval.can_withdraw ? (
              <Button icon={<Undo2 className="h-3.5 w-3.5" />} loading={withdraw.isPending} onClick={() => withdraw.mutate()} data-testid="approval-withdraw">
                Withdraw request
              </Button>
            ) : null}
            {approval.can_decide ? (
              <>
                <Button
                  variant="danger"
                  icon={<X className="h-3.5 w-3.5" />}
                  loading={decide.isPending && decide.variables === 'reject'}
                  disabled={decide.isPending}
                  onClick={() => {
                    if (!comment.trim()) {
                      setNeedComment(true)
                      return
                    }
                    decide.mutate('reject')
                  }}
                  data-testid="approval-reject"
                >
                  Reject
                </Button>
                <Button variant="primary" icon={<Check className="h-3.5 w-3.5" />} loading={decide.isPending && decide.variables === 'approve'} disabled={decide.isPending} onClick={() => decide.mutate('approve')} data-testid="approval-approve">
                  Approve
                </Button>
              </>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(a) => (
          <div className="space-y-4" data-testid="approval-detail" data-status={a.status}>
            {decide.error || withdraw.error ? <ErrorBanner error={decide.error ?? withdraw.error} /> : null}
            <Facts
              columns={3}
              items={[
                { label: 'Requested by', value: a.requester_name },
                { label: 'Department', value: a.department ?? '–' },
                { label: 'Amount', value: a.amount === null || a.amount === undefined ? '–' : <span className="nums font-semibold">{money(a.amount)}</span> },
                { label: 'Submitted', value: dateTime(a.submitted_at) },
                { label: 'Decided', value: a.decided_at ? dateTime(a.decided_at) : 'Not yet' },
                { label: 'Submitted through', value: a.channel === 'agent' ? <Badge tone="violet">Agent</Badge> : toLabel(a.channel) },
              ]}
            />
            {link ? (
              <Link to={link} className="inline-block text-sm font-medium text-accent-text hover:underline">
                Open the {toLabel(a.subject_type).toLowerCase()} this request is about
              </Link>
            ) : null}
            <DrawerSection title="Policy rule that applied">
              <p className="text-sm text-fg">{a.policy_rule ?? 'No policy rule is recorded for this request.'}</p>
              {a.auto_approved ? <p className="mt-1 text-xs text-fg-3">The amount is below the approval threshold, so the policy approved it without a human step.</p> : null}
            </DrawerSection>
            <DrawerSection title="Approval chain">
              <ApprovalChain steps={a.steps ?? []} autoApproved={a.auto_approved} />
              {a.status === 'pending' && a.waiting_for && a.waiting_for.length > 0 ? (
                <p className="mt-2 text-xs text-fg-2">
                  Waiting for {a.waiting_for.join(', ')}
                  {a.waiting_for_role ? ` (${a.waiting_for_role})` : ''}.
                </p>
              ) : null}
            </DrawerSection>
            {a.payload && Object.keys(a.payload).length > 0 ? (
              <DrawerSection title="What is requested">
                <PayloadFacts payload={a.payload as Record<string, unknown>} />
              </DrawerSection>
            ) : null}
            {a.can_decide ? (
              <DrawerSection title="Your decision">
                <Field label="Comment" hint="Shown to the requester and stored in the audit log. Required when you reject." error={needComment && !comment.trim() ? 'Give a reason for the rejection.' : null}>
                  <Textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={3} aria-label="Decision comment" />
                </Field>
              </DrawerSection>
            ) : a.status === 'pending' ? (
              <Note tone="info">{a.can_withdraw ? 'This is your request. You cannot decide it yourself, but you can withdraw it.' : 'You are not an approver for the current step.'}</Note>
            ) : null}
          </div>
        )}
      </QueryView>
    </Drawer>
  )
}

const columns: Column<Approval>[] = [
  { key: 'number', header: 'Request', sortable: true, render: (r) => <span className="whitespace-nowrap font-medium text-fg">{r.number}</span> },
  { key: 'type_label', header: 'Type', sortable: true, sortKey: 'type' },
  { key: 'title', header: 'Subject', render: (r) => <span className="block min-w-[12rem]">{r.title}</span> },
  { key: 'requester_name', header: 'Requester', sortable: true, sortKey: 'requester', hideOnMobile: true },
  { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
  { key: 'amount', header: 'Amount', sortable: true, align: 'right', render: (r) => (r.amount === null || r.amount === undefined ? '–' : money(r.amount)) },
  { key: 'submitted_at', header: 'Submitted', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.submitted_at)}</span> },
  {
    key: 'status',
    header: 'Status',
    sortable: true,
    render: (r) => (
      <span className="flex flex-col gap-0.5">
        <span className="flex flex-wrap items-center gap-1">
          <StatusBadge status={r.status} text={r.auto_approved ? 'Approved automatically' : undefined} />
          {r.channel === 'agent' ? <Badge tone="violet">Agent</Badge> : null}
        </span>
        {r.status === 'pending' && r.waiting_for && r.waiting_for.length > 0 ? <span className="text-xs text-fg-3">Waiting for {r.waiting_for_role ?? r.waiting_for.join(', ')}</span> : null}
      </span>
    ),
  },
]

function Queues() {
  const { can } = useSession()
  const options = useOptions()
  const [params, setParams] = useSearchParams()
  const counts = useQuery({ queryKey: ['/api/approvals/counts'], queryFn: () => api.get<ApprovalCounts>('/api/approvals/counts') })
  const all = can('approvals.read_all')
  const decides = can('approvals.decide')
  const scope = params.get('scope') ?? (decides ? 'to_decide' : 'mine')
  const request = params.get('request')
  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key === 'scope') next.delete('page')
    setParams(next, { replace: true })
  }
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Number, subject or requester' },
    { key: 'status', label: 'Status', type: 'select', options: STATUSES },
    { key: 'type', label: 'Type', type: 'select', options: options.approvalTypes },
  ]
  const tabs = [
    ...(decides ? [{ value: 'to_decide', label: 'Waiting for my decision', count: counts.data?.to_decide ?? null }] : []),
    { value: 'mine', label: 'My requests', count: counts.data?.mine_pending ?? null },
    ...(all ? [{ value: 'all', label: 'All requests', count: counts.data?.pending ?? null }] : []),
  ]
  return (
    <PageBody>
      <Card pad={false}>
        <LocalTabs className="px-2" tabs={tabs} value={scope} onChange={(value) => setParam('scope', value)} />
        <ResourceTable<Approval>
          key={scope}
          path="/api/approvals"
          columns={columns}
          rowKey={(r) => r.id}
          filters={filters}
          fixed={{ scope }}
          defaultSort={{ key: 'submitted_at', order: 'desc' }}
          exportPath="/api/approvals/export"
          onRowClick={(r) => setParam('request', r.id)}
          selectedKey={request}
          summary={() => (scope === 'to_decide' ? 'Requests where the current step is yours. Nobody approves their own request: it escalates to the next role.' : scope === 'mine' ? 'Requests you submitted, with where each one stands.' : 'Every request in the company. The tab count is the number still pending.')}
        />
      </Card>
      {request ? <ApprovalDrawer key={request} id={request} onClose={() => setParam('request', null)} /> : null}
    </PageBody>
  )
}

/* ---------- policies ---------- */

function PolicyChangeDialog({ policy, onClose }: { policy: Policy; onClose: () => void }) {
  const options = useOptions()
  const [min, setMin] = useState(String(policy.min_amount ?? 0))
  const [max, setMax] = useState(policy.max_amount === null || policy.max_amount === undefined ? '' : String(policy.max_amount))
  const [roles, setRoles] = useState<string[]>(policy.approver_roles ?? [])
  const [active, setActive] = useState(policy.active ?? true)
  const write = useWrite<void, ActionOutcome>(
    () =>
      api.post<ActionOutcome>(`/api/approvals/policies/${policy.id}/propose-change`, {
        min_amount: min.trim() === '' ? undefined : Number(min),
        max_amount: max.trim() === '' ? null : Number(max),
        approver_roles: roles,
        active,
      }),
    { silent: true },
  )
  return (
    <Dialog
      title={`Propose a change to "${policy.name}"`}
      description="A policy change is itself an approval request. The rule stays as it is until the change is approved."
      onClose={onClose}
      width={560}
      footer={
        write.outcome ? (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" loading={write.isPending} onClick={() => write.mutate()}>
              Submit change for approval
            </Button>
          </>
        )
      }
    >
      {write.outcome ? (
        <OutcomeBanner outcome={write.outcome} />
      ) : (
        <div className="space-y-3">
          <Note tone="info">Current rule: {policy.rule}</Note>
          <div className="grid grid-cols-1 gap-3 xs:grid-cols-2">
            <Field label="From amount (EUR)">
              <Input type="number" min={0} step="any" value={min} onChange={(e) => setMin(e.target.value)} />
            </Field>
            <Field label="Up to amount (EUR)" hint="Leave empty for no upper limit.">
              <Input type="number" min={0} step="any" value={max} onChange={(e) => setMax(e.target.value)} />
            </Field>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-fg-2">Approver roles, in order</div>
            <div className="grid grid-cols-1 gap-1.5 xs:grid-cols-2">
              {options.roles.map((role) => (
                <Checkbox key={role.value} checked={roles.includes(role.value)} onChange={(on) => setRoles(on ? [...roles, role.value] : roles.filter((r) => r !== role.value))} label={`${role.label}${roles.includes(role.value) ? ` (step ${roles.indexOf(role.value) + 1})` : ''}`} />
              ))}
            </div>
            <p className="mt-1 text-xs text-fg-3">No approver role means requests in this band are approved automatically.</p>
          </div>
          <Checkbox checked={active} onChange={setActive} label="Rule is active" />
          {write.error ? <ErrorBanner error={write.error} /> : null}
        </div>
      )}
    </Dialog>
  )
}

export function PoliciesPanel() {
  const { can } = useSession()
  const query = useQuery({ queryKey: ['/api/approvals/policies'], queryFn: () => api.get<Policy[]>('/api/approvals/policies') })
  const [editing, setEditing] = useState<Policy | null>(null)
  const manage = can('approvals.policies.manage')
  return (
    <>
      <QueryView query={query}>
        {(policies) => {
          const types = Array.from(new Set(policies.map((p) => p.type_label)))
          return (
            <div className="space-y-4">
              {types.map((type) => (
                <Card key={type} pad={false}>
                  <div className="border-b border-line px-4 py-2.5 text-sm font-semibold text-fg">{type}</div>
                  <DataTable<Policy>
                    dense
                    rows={policies.filter((p) => p.type_label === type).sort((a, b) => (a.min_amount ?? 0) - (b.min_amount ?? 0))}
                    rowKey={(r) => r.id}
                    columns={[
                      { key: 'name', header: 'Rule', render: (r) => <span className="font-medium text-fg">{r.name}</span> },
                      { key: 'band', header: 'Amount band', render: (r) => <span className="nums whitespace-nowrap">{r.max_amount === null || r.max_amount === undefined ? `From ${byFormat(r.min_amount, 'currency')}` : `${byFormat(r.min_amount, 'currency')} to ${byFormat(r.max_amount, 'currency')}`}</span> },
                      { key: 'approvers', header: 'Approvers, in order', render: (r) => ((r.approver_role_names ?? []).length === 0 ? <Badge tone="ok">Approved automatically</Badge> : <span>{(r.approver_role_names ?? []).join(' → ')}</span>) },
                      { key: 'active', header: 'State', render: (r) => <StatusBadge status={r.active ? 'active' : 'inactive'} /> },
                      ...(manage
                        ? [
                            {
                              key: 'edit',
                              header: '',
                              render: (r: Policy) => (
                                <Button size="sm" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEditing(r)}>
                                  Propose change
                                </Button>
                              ),
                            } as Column<Policy>,
                          ]
                        : []),
                    ]}
                  />
                </Card>
              ))}
              <p className="text-xs text-fg-3">The server applies these rules to every request, whether it comes from a form, the agent, a workflow or an import. {manage ? 'Changing a rule is itself subject to approval.' : 'Only an administrator can propose changes.'}</p>
            </div>
          )
        }}
      </QueryView>
      {editing ? <PolicyChangeDialog policy={editing} onClose={() => setEditing(null)} /> : null}
    </>
  )
}

export default function ApprovalsPage() {
  const counts = useQuery({ queryKey: ['/api/approvals/counts'], queryFn: () => api.get<ApprovalCounts>('/api/approvals/counts') })
  const { tabs } = useModuleTabs([
    { to: '/approvals', label: 'Requests', end: true, count: counts.data?.to_decide ?? null },
    { to: '/approvals/policies', label: 'Policies' },
  ])
  return (
    <ModulePage title="Approval Center" description="Every request that needs a decision, the rule that routed it and the chain of approvers. Decisions are recorded in the audit log." module="approvals" tabs={tabs}>
      <Routes>
        <Route index element={<Queues />} />
        <Route
          path="policies"
          element={
            <PageBody>
              <PoliciesPanel />
            </PageBody>
          }
        />
        <Route path="*" element={<UnknownTab to="/approvals" label="Approvals" />} />
      </Routes>
    </ModulePage>
  )
}


