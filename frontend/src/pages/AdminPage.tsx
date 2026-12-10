import { useMemo, useState } from 'react'
import { Route, Routes } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Cpu, KeyRound, Lock, PlugZap, RotateCcw, Save, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import type { AdminUser, Autonomy, ModelStatus, PermissionMatrix, Row, SystemInfo } from '../api/types'
import { date, label as toLabel, number } from '../lib/format'
import { useOptions, useSession } from '../state/session'
import { EngineChip } from '../agent/RunTrace'
import { DataTable } from '../components/DataTable'
import { ModulePage, TabRedirect, UnknownTab, useModuleTabs } from '../components/Module'
import { ErrorBanner, useWrite } from '../components/Outcome'
import { ConfirmDialog } from '../components/overlays'
import { QueryView } from '../components/states'
import { Badge, Button, Card, CardHeader, Facts, Field, Input, Note, PageBody, Select, cx } from '../components/ui'
import { PoliciesPanel } from './ApprovalsPage'

/* ---------- users and roles ---------- */

function UsersTab() {
  const options = useOptions()
  const { session } = useSession()
  const query = useQuery({ queryKey: ['/api/admin/users'], queryFn: () => api.get<AdminUser[]>('/api/admin/users') })
  const change = useWrite<{ id: string; role: string }, AdminUser>(({ id, role }) => api.patch<AdminUser>(`/api/admin/users/${id}`, { role }), { success: (u) => `${u.name} is now ${u.role_name}`, successBody: () => 'The new permissions apply from their next request.' })
  return (
    <PageBody>
      {change.error ? <ErrorBanner error={change.error} /> : null}
      <Card pad={false}>
        <CardHeader className="p-4 pb-3" title="Users and roles" hint="Accounts that can sign in to this company. A role is a set of permissions; the matrix is on the Permissions tab." />
        <QueryView query={query}>
          {(users) => (
            <DataTable<AdminUser>
              rows={users}
              rowKey={(r) => r.id}
              columns={[
                { key: 'name', header: 'Name', render: (r) => <span className="font-medium text-fg">{r.name}{r.id === session.user.id ? <Badge className="ml-1.5">You</Badge> : null}</span> },
                { key: 'email', header: 'Email', hideOnMobile: true },
                { key: 'title', header: 'Title', hideOnMobile: true },
                { key: 'department', header: 'Department', hideOnMobile: true },
                {
                  key: 'role',
                  header: 'Role',
                  render: (r) => (
                    <Select
                      aria-label={`Role of ${r.name}`}
                      className="w-auto min-w-[12rem]"
                      value={r.role}
                      disabled={change.isPending && change.variables?.id === r.id}
                      onChange={(e) => change.mutate({ id: r.id, role: e.target.value })}
                      options={options.roles.some((o) => o.value === r.role) ? options.roles : [...options.roles, { value: r.role, label: r.role_name }]}
                    />
                  ),
                },
              ]}
            />
          )}
        </QueryView>
      </Card>
    </PageBody>
  )
}

/* ---------- permission matrix ---------- */

interface PermissionRow {
  key: string
  group: string
  description: string
  automation_only: boolean
}

interface RoleRow {
  key: string
  name: string
  description: string
  is_system: boolean
  permissions: string[]
  users: number
}

function PermissionsTab() {
  const query = useQuery({ queryKey: ['/api/admin/permissions'], queryFn: () => api.get<PermissionMatrix>('/api/admin/permissions') })
  const [draft, setDraft] = useState<Record<string, string[]>>({})
  const [group, setGroup] = useState('')
  const save = useWrite<string, PermissionMatrix>((role) => api.put<PermissionMatrix>(`/api/admin/roles/${role}/permissions`, { permissions: draft[role] }), {
    success: 'Role permissions saved',
    successBody: () => 'They apply from the next request of every user with that role.',
    onSuccess: () => setDraft({}),
  })
  return (
    <PageBody>
      <QueryView query={query} rows={10}>
        {(matrix) => {
          const permissions = matrix.permissions as unknown as PermissionRow[]
          const roles = matrix.roles as unknown as RoleRow[]
          const constraints = matrix.constraints as { administrator_forbidden?: string[]; administrator_required?: string[]; note?: string }
          const groups = Array.from(new Set(permissions.map((p) => p.group)))
          const shown = permissions.filter((p) => !group || p.group === group)
          const held = (role: RoleRow) => draft[role.key] ?? role.permissions
          const dirtyRoles = roles.filter((r) => draft[r.key] && JSON.stringify([...draft[r.key]].sort()) !== JSON.stringify([...r.permissions].sort()))
          const locked = (role: RoleRow, permission: PermissionRow): string | null => {
            if (role.is_system) return 'System roles cannot be edited.'
            if (permission.automation_only) return 'Reserved for system roles.'
            if (role.key === 'administrator' && constraints.administrator_forbidden?.includes(permission.key)) return 'Segregation of duties: the administrator cannot hold this permission.'
            if (role.key === 'administrator' && constraints.administrator_required?.includes(permission.key)) return 'The administrator role must keep this permission.'
            return null
          }
          const toggle = (role: RoleRow, key: string) => {
            const current = held(role)
            setDraft({ ...draft, [role.key]: current.includes(key) ? current.filter((k) => k !== key) : [...current, key] })
          }
          return (
            <>
              {constraints.note ? <Note tone="info" icon={<Lock className="h-4 w-4 text-accent" />}>{constraints.note}</Note> : null}
              {save.error ? <ErrorBanner error={save.error} /> : null}
              <Card pad={false}>
                <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2.5">
                  <Select aria-label="Permission group" className="w-auto" value={group} onChange={(e) => setGroup(e.target.value)} options={groups.map((g) => ({ value: g, label: g }))} placeholder="All groups" />
                  <span className="text-xs text-fg-3">
                    {shown.length} permissions, {roles.length} roles
                  </span>
                  <div className="ml-auto flex flex-wrap items-center gap-2">
                    {dirtyRoles.length > 0 ? (
                      <Button variant="ghost" onClick={() => setDraft({})}>
                        Discard changes
                      </Button>
                    ) : null}
                    {dirtyRoles.map((role) => (
                      <Button key={role.key} variant="primary" icon={<Save className="h-3.5 w-3.5" />} loading={save.isPending && save.variables === role.key} onClick={() => save.mutate(role.key)}>
                        Save {role.name}
                      </Button>
                    ))}
                  </div>
                </div>
                <div className="scroll-thin max-h-[calc(100vh-18rem)] overflow-auto">
                  <table className="w-full border-collapse text-sm" data-testid="permission-matrix">
                    <thead className="sticky top-0 z-[1] bg-panel shadow-[0_1px_0_rgb(var(--line))]">
                      <tr>
                        <th scope="col" className="min-w-[16rem] px-3 py-2 text-left text-xs font-medium text-fg-3">
                          Permission
                        </th>
                        {roles.map((role) => (
                          <th key={role.key} scope="col" className="px-2 py-2 text-center align-bottom text-xs font-medium text-fg-2" title={role.description}>
                            <div className="mx-auto max-w-[6.5rem] leading-tight text-fg">{role.name}</div>
                            <div className="font-normal text-fg-3">{role.is_system ? 'system' : role.users === 1 ? '1 user' : `${role.users} users`}</div>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {groups
                        .filter((g) => !group || g === group)
                        .map((g) => [
                          <tr key={`g-${g}`} className="bg-bg/80">
                            <th scope="colgroup" colSpan={roles.length + 1} className="px-3 py-1.5 text-left text-xs font-semibold text-fg-2">
                              {g}
                            </th>
                          </tr>,
                          ...shown
                            .filter((p) => p.group === g)
                            .map((p) => (
                              <tr key={p.key} className="border-b border-line/70 hover:bg-accent-soft/30">
                                <th scope="row" className="px-3 py-1.5 text-left font-normal">
                                  <code className="font-mono text-xs text-fg">{p.key}</code>
                                  <div className="text-xs text-fg-3">{p.description}</div>
                                </th>
                                {roles.map((role) => {
                                  const reason = locked(role, p)
                                  const on = held(role).includes(p.key)
                                  const changed = on !== role.permissions.includes(p.key)
                                  return (
                                    <td key={role.key} className={cx('px-2 py-1.5 text-center', changed && 'bg-warn-soft')}>
                                      <input
                                        type="checkbox"
                                        className="h-4 w-4 accent-[rgb(var(--accent))] disabled:opacity-40"
                                        aria-label={`${role.name}: ${p.key}`}
                                        title={reason ?? undefined}
                                        checked={on}
                                        disabled={Boolean(reason)}
                                        onChange={() => toggle(role, p.key)}
                                      />
                                    </td>
                                  )
                                })}
                              </tr>
                            )),
                        ])}
                    </tbody>
                  </table>
                </div>
              </Card>
            </>
          )
        }}
      </QueryView>
    </PageBody>
  )
}

/* ---------- agent autonomy ---------- */

const MODE_LABEL: Record<string, string> = {
  auto: 'Execute and report',
  confirm: 'Show a preview and wait for confirmation',
  confirm_and_approval: 'Confirmation, then the approval chain',
}

function AutonomyTab() {
  const query = useQuery({ queryKey: ['/api/admin/autonomy'], queryFn: () => api.get<Autonomy>('/api/admin/autonomy') })
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [minutes, setMinutes] = useState<string | null>(null)
  const save = useWrite<void, Autonomy>(() => api.put<Autonomy>('/api/admin/autonomy', { ...draft, confirmation_minutes: minutes === null ? undefined : Number(minutes) }), {
    success: 'Autonomy settings saved',
    successBody: () => 'They apply to the next request the agent handles.',
    onSuccess: () => {
      setDraft({})
      setMinutes(null)
    },
  })
  return (
    <PageBody>
      <QueryView query={query}>
        {(a) => {
          const tiers = a.tiers as unknown as { tier: string; mode: string; options: string[]; description: string }[]
          const dirty = Object.keys(draft).length > 0 || minutes !== null
          return (
            <Card>
              <CardHeader title="Agent autonomy by risk tier" hint="How far the agent may go on its own. Every tool has a risk tier; the tier decides whether the agent executes, asks first, or must go through the approval chain." />
              {save.error ? <ErrorBanner error={save.error} className="mt-3" /> : null}
              <ul className="mt-3 divide-y divide-line rounded-md border border-line" data-testid="autonomy-tiers">
                {tiers.map((tier) => {
                  const fixed = tier.options.length <= 1 || !a.can_edit
                  return (
                    <li key={tier.tier} className="grid grid-cols-1 gap-x-4 gap-y-2 px-3 py-3 md:grid-cols-[7rem_1fr_19rem] md:items-center">
                      <div>
                        <Badge tone={tier.tier === 'high' ? 'danger' : tier.tier === 'medium' ? 'warn' : tier.tier === 'low' ? 'info' : 'neutral'}>{toLabel(tier.tier)} risk</Badge>
                      </div>
                      <p className="text-sm text-fg-2">{tier.description}</p>
                      <div>
                        <Select aria-label={`${toLabel(tier.tier)} risk mode`} value={draft[tier.tier] ?? tier.mode} disabled={fixed} onChange={(e) => setDraft({ ...draft, [tier.tier]: e.target.value })} options={tier.options.map((o) => ({ value: o, label: MODE_LABEL[o] ?? toLabel(o) }))} />
                        {tier.options.length <= 1 ? <div className="mt-1 flex items-center gap-1 text-xs text-fg-3"><Lock className="h-3 w-3" aria-hidden />Not configurable</div> : null}
                      </div>
                    </li>
                  )
                })}
              </ul>
              <div className="mt-4 flex flex-wrap items-end gap-3">
                <Field label="A confirmation stays valid for (minutes)" className="w-64" hint="After that the preview expires and must be requested again.">
                  <Input type="number" min={1} max={120} value={minutes ?? String(a.confirmation_minutes)} disabled={!a.can_edit} onChange={(e) => setMinutes(e.target.value)} />
                </Field>
                {a.can_edit ? (
                  <Button variant="primary" icon={<Save className="h-3.5 w-3.5" />} loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()} className="mb-5">
                    Save autonomy settings
                  </Button>
                ) : null}
              </div>
              <Note tone="info">These settings never widen what a person may do: the agent acts with the permissions of the signed-in user, and high-risk actions always need both a confirmation and the approval chain.</Note>
            </Card>
          )
        }}
      </QueryView>
    </PageBody>
  )
}

/* ---------- model provider ---------- */

interface Provider {
  id: string
  name: string
  needs_key: boolean
  configured: boolean
  key_hint: string | null
  key_source: string | null
  base_url: string | null
}

function ModelTab() {
  const client = useQueryClient()
  const query = useQuery({ queryKey: ['/api/settings/model'], queryFn: () => api.get<ModelStatus>('/api/settings/model') })
  const [provider, setProvider] = useState<string | null>(null)
  const [model, setModel] = useState('')
  const [key, setKey] = useState('')
  const [baseUrl, setBaseUrl] = useState<string | null>(null)
  const [test, setTest] = useState<{ ok: boolean; message: string; latency_ms: number } | null>(null)
  const refresh = () => client.invalidateQueries({ queryKey: ['/api/settings/model'] })
  const providers = useMemo(() => ((query.data?.providers ?? []) as unknown as Provider[]), [query.data])
  const active = (query.data?.active ?? null) as { provider?: string; model?: string } | null
  const chosenId = provider ?? active?.provider ?? providers[0]?.id ?? ''
  const chosen = providers.find((p) => p.id === chosenId)
  const modelName = model || (active?.provider === chosenId ? (active?.model ?? '') : '')
  const save = useWrite<void, ModelStatus>(
    // The key field is write-only: it is sent when typed and never read back from the server.
    () => api.put<ModelStatus>('/api/settings/model', { provider: chosenId, model: modelName.trim() || undefined, api_key: key.trim() || undefined, base_url: (baseUrl ?? chosen?.base_url ?? '').trim() || undefined }),
    {
      success: 'Model settings saved',
      successBody: (s) => s.label,
      onSuccess: () => {
        setKey('')
        setTest(null)
        void refresh()
      },
    },
  )
  const run = useWrite<void, { ok: boolean; message: string; latency_ms: number }>(() => api.post('/api/settings/model/test', { provider: chosenId, model: modelName.trim() }), { silent: true, onSuccess: setTest })
  const remove = useWrite<void, ModelStatus>(() => api.delete<ModelStatus>('/api/settings/model', { provider: chosenId }), {
    success: 'Stored key removed',
    successBody: (s) => s.label,
    onSuccess: () => {
      setKey('')
      void refresh()
    },
  })
  return (
    <PageBody>
      <QueryView query={query}>
        {(status) => (
          <>
            <Card>
              <CardHeader title="Agent engine" actions={<EngineChip label={status.label} engine={status.engine} model={(status.active as Row | null)?.model} />} />
              <p className="mt-2 text-sm text-fg-2">{status.note}</p>
            </Card>
            <Card>
              <CardHeader title="Language model provider" hint="Optional. Without a model the deterministic engine keeps working." />
              <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-3" role="radiogroup" aria-label="Provider">
                {providers.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    role="radio"
                    aria-checked={p.id === chosenId}
                    onClick={() => {
                      setProvider(p.id)
                      setModel('')
                      setKey('')
                      setBaseUrl(null)
                      setTest(null)
                    }}
                    className={cx('flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm', p.id === chosenId ? 'border-accent bg-accent-soft' : 'border-line-strong bg-panel hover:bg-sunken')}
                  >
                    <span className="flex items-center gap-2 font-medium text-fg">
                      <Cpu className="h-4 w-4 text-fg-3" aria-hidden />
                      {p.name}
                    </span>
                    <span className="flex items-center gap-1">
                      {active?.provider === p.id ? <Badge tone="ok">In use</Badge> : null}
                      {p.configured ? <Badge tone="info">Key stored</Badge> : p.needs_key ? <Badge>No key</Badge> : <Badge>Local</Badge>}
                    </span>
                  </button>
                ))}
              </div>
              {chosen ? (
                <form
                  className="mt-4 grid max-w-2xl grid-cols-1 gap-3 sm:grid-cols-2"
                  data-testid="model-form"
                  autoComplete="off"
                  onSubmit={(e) => {
                    e.preventDefault()
                    save.mutate()
                  }}
                >
                  <Field label="Model name" required hint="The identifier the provider uses for the model.">
                    <Input value={modelName} onChange={(e) => setModel(e.target.value)} placeholder="Model identifier" aria-label="Model name" />
                  </Field>
                  {chosen.base_url !== null || !chosen.needs_key ? (
                    <Field label="Base URL">
                      <Input type="url" value={baseUrl ?? chosen.base_url ?? ''} onChange={(e) => setBaseUrl(e.target.value)} />
                    </Field>
                  ) : (
                    <div className="hidden sm:block" />
                  )}
                  {chosen.needs_key ? (
                    <Field
                      label="API key"
                      className="sm:col-span-2"
                      hint={
                        chosen.configured
                          ? `A key is stored${chosen.key_hint ? ` (${chosen.key_hint})` : ''}${chosen.key_source ? `, from ${toLabel(chosen.key_source).toLowerCase()}` : ''}. It is never displayed. Type a new key only to replace it.`
                          : 'Stored on the server in the data folder and never displayed again.'
                      }
                    >
                      <Input type="password" name="api_key" autoComplete="new-password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={chosen.configured ? 'Stored (hidden). Paste a new key to replace it' : 'Paste your API key'} aria-label="API key" data-testid="api-key-input" />
                    </Field>
                  ) : (
                    <Note tone="info" className="sm:col-span-2">This provider runs locally and needs no key.</Note>
                  )}
                  {save.error || run.error || remove.error ? <ErrorBanner error={save.error ?? run.error ?? remove.error} className="sm:col-span-2" /> : null}
                  {test ? (
                    <Note tone={test.ok ? 'ok' : 'warn'} className="sm:col-span-2" data-testid="model-test-result">
                      <div className="font-semibold">{test.ok ? 'The model answered' : 'The model did not answer'}</div>
                      {test.message}
                      {test.ok ? ` (${number(test.latency_ms)} ms)` : ''}
                    </Note>
                  ) : null}
                  <div className="flex flex-wrap gap-2 sm:col-span-2">
                    <Button type="submit" variant="primary" icon={<Save className="h-3.5 w-3.5" />} loading={save.isPending} disabled={!modelName.trim() || (chosen.needs_key && !chosen.configured && !key.trim())}>
                      Save and use this model
                    </Button>
                    <Button icon={<PlugZap className="h-3.5 w-3.5" />} loading={run.isPending} disabled={!modelName.trim() || (chosen.needs_key && !chosen.configured)} title={chosen.needs_key && !chosen.configured ? 'Save a key first' : 'Sends one short request to the provider'} onClick={() => run.mutate()}>
                      Test connection
                    </Button>
                    {chosen.configured && chosen.key_source !== 'environment' ? (
                      <Button variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} loading={remove.isPending} onClick={() => remove.mutate()}>
                        Remove stored key
                      </Button>
                    ) : null}
                  </div>
                  <p className="flex items-start gap-1.5 text-xs text-fg-3 sm:col-span-2">
                    <KeyRound className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
                    Testing sends one short request to the provider and may be billed by them. Business data is not included in the test.
                  </p>
                </form>
              ) : null}
            </Card>
          </>
        )}
      </QueryView>
    </PageBody>
  )
}

/* ---------- company and system ---------- */

function SystemTab() {
  const { session, refresh } = useSession()
  const options = useOptions()
  const query = useQuery({ queryKey: ['/api/admin/system'], queryFn: () => api.get<SystemInfo>('/api/admin/system') })
  const [confirm, setConfirm] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const reset = useWrite<void, { reset: boolean; reference_date: string; message: string }>(() => api.post('/api/admin/reset-demo'), {
    silent: true,
    onSuccess: (r) => {
      setConfirm(false)
      setDone(r.message)
      void refresh()
    },
  })
  const company = session.company as Row
  return (
    <PageBody>
      <Card>
        <CardHeader title="Company" hint="The company you are signed in to. Other companies are chosen at the top of the sidebar." />
        <div className="mt-3">
          <Facts
            columns={3}
            items={[
              { label: 'Name', value: String(company.name) },
              { label: 'Legal name', value: String(company.legal_name ?? '–') },
              { label: 'Currency', value: String(company.currency ?? 'EUR') },
              { label: 'Kind', value: company.is_demo ? 'Demonstration company with seeded data' : 'Company created here (starts empty)' },
              { label: 'Departments', value: options.departments.length > 0 ? options.departments.map((d) => d.label).join(', ') : 'None yet' },
              { label: 'Companies you can open', value: number(session.companies.length) },
            ]}
          />
        </div>
      </Card>
      <Card>
        <CardHeader title="System" />
        <QueryView query={query}>
          {(s) => (
            <div className="mt-3 space-y-4">
              <Facts
                columns={3}
                items={[
                  { label: 'Version', value: s.version },
                  { label: 'Schema version', value: number(s.schema_version) },
                  { label: 'Agent engine', value: toLabel(s.engine) },
                  { label: 'Today, as the server sees it', value: date(s.today) },
                  { label: 'Demo data is relative to', value: date(s.reference_date) },
                  { label: 'Data folder', value: <code className="break-all font-mono text-xs">{s.data_folder}</code> },
                ]}
              />
              <div>
                <h3 className="mb-1.5 text-xs font-medium text-fg-3">Records in this company</h3>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(s.records as Record<string, number>).map(([key, count]) => (
                    <span key={key} className="rounded-md border border-line bg-bg px-2.5 py-1 text-xs text-fg-2">
                      {toLabel(key)} <span className="nums ml-1 font-semibold text-fg">{number(count)}</span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </QueryView>
      </Card>
      {session.company.is_demo ? (
        <Card className="border-danger/30">
          <CardHeader title="Reset demo data" hint="Removes everything created in the demo company (records, conversations, imports, connections, audit entries) and seeds NovaTech again relative to today." />
          {done ? (
            <Note tone="ok" className="mt-3" data-testid="reset-result">
              {done}
            </Note>
          ) : null}
          {reset.error && !confirm ? <ErrorBanner error={reset.error} className="mt-3" /> : null}
          <div className="mt-3">
            <Button variant="danger" icon={<RotateCcw className="h-3.5 w-3.5" />} onClick={() => setConfirm(true)} data-testid="reset-demo">
              Reset demo data
            </Button>
          </div>
        </Card>
      ) : null}
      {confirm ? (
        <ConfirmDialog
          title="Reset the demo data?"
          body={
            <>
              {reset.error ? <ErrorBanner error={reset.error} className="mb-2" /> : null}
              Everything created in the demo company since it was seeded is deleted and cannot be recovered. Other companies are not touched.
            </>
          }
          confirmLabel="Reset demo data"
          danger
          busy={reset.isPending}
          onConfirm={() => reset.mutate()}
          onClose={() => setConfirm(false)}
        />
      ) : null}
    </PageBody>
  )
}

export default function AdminPage() {
  const { tabs, firstAllowed } = useModuleTabs([
    { to: '/admin', label: 'Users and roles', end: true, permissions: ['admin.manage'] },
    { to: '/admin/permissions', label: 'Permissions', permissions: ['admin.manage'] },
    { to: '/admin/policies', label: 'Approval policies', permissions: ['admin.manage', 'approvals.policies.manage'] },
    { to: '/admin/autonomy', label: 'Agent autonomy', permissions: ['admin.manage'] },
    { to: '/admin/model', label: 'AI model', permissions: ['admin.manage'] },
    { to: '/admin/system', label: 'Company and system', permissions: ['admin.manage'] },
  ])
  return (
    <ModulePage title="Administration" description="Users, roles and permissions, approval policies, how far the agent may act on its own, the language model, and the system." module="admin" tabs={tabs}>
      <Routes>
        <Route index element={firstAllowed === '/admin' ? <UsersTab /> : <TabRedirect to={firstAllowed} />} />
        <Route path="permissions" element={<PermissionsTab />} />
        <Route
          path="policies"
          element={
            <PageBody>
              <PoliciesPanel />
            </PageBody>
          }
        />
        <Route path="autonomy" element={<AutonomyTab />} />
        <Route path="model" element={<ModelTab />} />
        <Route path="system" element={<SystemTab />} />
        <Route path="*" element={<UnknownTab to="/admin" label="Administration" />} />
      </Routes>
    </ModulePage>
  )
}
