import { useMemo, useState } from 'react'
import { Link, Route, Routes, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowDownToLine, ArrowUpFromLine, Copy, FileUp, FlaskConical, KeyRound, Play, Plug, Plus, RefreshCw, RotateCcw, Search, Send, Trash2, Unplug } from 'lucide-react'
import { api } from '../../api/client'
import type { ConnectionOutcome, ImportBatch, Integration, IntegrationOverview, Row, Subscription, Subscriptions, SyncOutcome, SyncRun, UndoResult, WebhookDelivery } from '../../api/types'
import { dateTime, duration, label as toLabel, number } from '../../lib/format'
import { useAgentRecord } from '../../state/dock'
import { useSession } from '../../state/session'
import { DataTable, ResourceTable, type Column } from '../../components/DataTable'
import { ModulePage, UnknownTab, useModuleTabs } from '../../components/Module'
import { ErrorBanner, useWrite } from '../../components/Outcome'
import { ConfirmDialog, Dialog, Drawer, DrawerSection } from '../../components/overlays'
import { EmptyState, QueryView } from '../../components/states'
import { Badge, Button, Card, CardHeader, Checkbox, Facts, Field, Input, Lettermark, Note, PageBody, Select, SimulatedBadge, StatusBadge, cx } from '../../components/ui'
import { ImportWizard } from './ImportWizard'
import { IntegrationStatus, statusLook } from './status'

const STATUS_ORDER = ['connected', 'simulated', 'needs_configuration', 'error', 'not_connected']

function isSimRun(run: { mode?: string | null; simulated?: boolean | null }) {
  return run.mode === 'simulated' || Boolean(run.simulated)
}

function useImportParam() {
  const [params, setParams] = useSearchParams()
  const value = params.get('import')
  const set = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('import', id)
    else next.delete('import')
    setParams(next, { replace: true })
  }
  return [value, set] as const
}

/* ---------- marketplace ---------- */

function DirectionChips({ directions }: { directions: string[] }) {
  return (
    <span className="flex items-center gap-1 text-2xs text-fg-3">
      {directions.includes('inbound') ? (
        <span className="inline-flex items-center gap-0.5" title="Reads data into EnterpriseOS">
          <ArrowDownToLine className="h-3 w-3" aria-hidden />
          In
        </span>
      ) : null}
      {directions.includes('outbound') ? (
        <span className="inline-flex items-center gap-0.5" title="Sends data out of EnterpriseOS">
          <ArrowUpFromLine className="h-3 w-3" aria-hidden />
          Out
        </span>
      ) : null}
    </span>
  )
}

export function IntegrationCard({ integration, onOpen }: { integration: Integration; onOpen: () => void }) {
  const simulated = integration.status === 'simulated'
  return (
    <button
      type="button"
      onClick={onOpen}
      data-testid="integration-card"
      data-connector={integration.key}
      className={cx(
        'flex h-full w-full flex-col rounded-lg border bg-panel p-3.5 text-left shadow-card transition-colors hover:border-accent/50',
        simulated ? 'border-dashed border-sim/50' : integration.status === 'connected' ? 'border-ok/40' : 'border-line',
      )}
    >
      <span className="flex items-start justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2.5">
          <Lettermark initials={integration.initials} color={integration.color} />
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold text-fg">{integration.name}</span>
            <DirectionChips directions={integration.directions} />
          </span>
        </span>
        <IntegrationStatus status={integration.status} />
      </span>
      <span className="mt-2.5 line-clamp-2 text-xs text-fg-2">{integration.description}</span>
      <span className={cx('mt-2 border-t pt-2 text-xs', simulated ? 'border-sim/30 text-sim' : 'border-line text-fg-3')}>
        {simulated ? `Demo simulator running. ${integration.simulated_record_count ?? 0} simulated records loaded. Nothing is connected.` : integration.working_mode}
      </span>
      {!simulated && (integration.simulated_record_count ?? 0) > 0 ? <span className="mt-1.5"><SimulatedBadge /> <span className="text-xs text-fg-3">{integration.simulated_record_count} records left from the simulator</span></span> : null}
      {integration.last_error ? <span className="mt-1.5 line-clamp-2 text-xs text-danger">{integration.last_error}</span> : null}
    </button>
  )
}

function Marketplace({ onImport }: { onImport: () => void }) {
  const [params, setParams] = useSearchParams()
  const query = useQuery({ queryKey: ['/api/integrations'], queryFn: () => api.get<IntegrationOverview>('/api/integrations') })
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const open = (key: string | null) => {
    const next = new URLSearchParams(params)
    if (key) next.set('connector', key)
    else next.delete('connector')
    setParams(next, { replace: true })
  }
  const selected = params.get('connector')
  return (
    <PageBody>
      <QueryView query={query} rows={8}>
        {(data) => {
          const needle = search.trim().toLowerCase()
          const shown = data.integrations.filter((i) => (!status || i.status === status) && (!needle || `${i.name} ${i.description} ${i.category}`.toLowerCase().includes(needle)))
          const counts = data.counts as Record<string, number>
          return (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative w-full xs:w-64">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-fg-3" aria-hidden />
                  <Input type="search" aria-label="Search integrations" placeholder="Search integrations" className="pl-8" value={search} onChange={(e) => setSearch(e.target.value)} />
                </div>
                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by status">
                  {STATUS_ORDER.filter((s) => counts[s]).map((s) => (
                    <button key={s} type="button" aria-pressed={status === s} onClick={() => setStatus(status === s ? '' : s)} className={cx('flex items-center gap-1.5 rounded-md border px-1.5 py-1 text-xs', status === s ? 'border-accent bg-accent-soft' : 'border-line bg-panel hover:bg-sunken')}>
                      <IntegrationStatus status={s} />
                      <span className="nums font-medium text-fg">{counts[s]}</span>
                    </button>
                  ))}
                </div>
                <div className="ml-auto">
                  <Button variant="primary" icon={<FileUp className="h-3.5 w-3.5" />} onClick={onImport} data-testid="import-file-button">
                    Import a file
                  </Button>
                </div>
              </div>
              <Note tone="info">
                <span className="font-medium">How to read the statuses.</span> {statusLook('connected').label}: {statusLook('connected').meaning} {statusLook('simulated').label}: {statusLook('simulated').meaning} {data.sync_note}
              </Note>
              {shown.length === 0 ? <EmptyState title="No integration matches" body="Clear the search or the status filter." /> : null}
              {data.categories.map((category) => {
                const items = shown.filter((i) => i.category === category)
                if (items.length === 0) return null
                return (
                  <section key={category} aria-label={category}>
                    <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg">
                      {category}
                      <span className="nums rounded-full bg-sunken px-1.5 text-2xs font-medium text-fg-2">{items.length}</span>
                    </h2>
                    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                      {items.map((integration) => (
                        <IntegrationCard key={integration.key} integration={integration} onOpen={() => open(integration.key)} />
                      ))}
                    </div>
                  </section>
                )
              })}
            </>
          )
        }}
      </QueryView>
      {selected ? <IntegrationDrawer key={selected} connectorKey={selected} onClose={() => open(null)} onImport={onImport} /> : null}
    </PageBody>
  )
}

/* ---------- detail drawer ---------- */

interface ConfigField {
  key: string
  label: string
  kind: string
  required: boolean
  placeholder?: string
  help?: string
  has_value?: boolean
}

function ConnectForm({ integration }: { integration: Integration }) {
  const fields = (integration.config_fields ?? []) as unknown as ConfigField[]
  const stored = (integration.config ?? {}) as Record<string, unknown>
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.filter((f) => f.kind !== 'secret').map((f) => [f.key, String(stored[f.key] ?? '')])))
  const [result, setResult] = useState<ConnectionOutcome | null>(null)
  const write = useWrite<void, ConnectionOutcome>(
    () => {
      const config: Record<string, string> = {}
      for (const field of fields) {
        const value = (values[field.key] ?? '').trim()
        // An empty secret field means "keep the stored value": it is not sent.
        if (field.kind === 'secret' && !value) continue
        config[field.key] = value
      }
      return api.post<ConnectionOutcome>(`/api/integrations/${integration.key}/connect`, { config })
    },
    { silent: true, onSuccess: setResult },
  )
  const missing = fields.filter((f) => f.required && !(values[f.key] ?? '').trim() && !(f.kind === 'secret' && f.has_value))
  return (
    <form
      className="space-y-3"
      data-testid="connect-form"
      onSubmit={(e) => {
        e.preventDefault()
        if (missing.length === 0) write.mutate()
      }}
    >
      {fields.map((field) => (
        <Field key={field.key} label={field.label} required={field.required} hint={field.kind === 'secret' ? `${field.help ? `${field.help}. ` : ''}${field.has_value ? 'A value is stored. It is never shown; type a new one to replace it.' : 'Stored on the server and never shown again.'}` : field.help || undefined}>
          <Input
            name={field.key}
            type={field.kind === 'secret' ? 'password' : field.kind === 'url' ? 'url' : 'text'}
            autoComplete="off"
            value={values[field.key] ?? ''}
            onChange={(e) => setValues((v) => ({ ...v, [field.key]: e.target.value }))}
            placeholder={field.kind === 'secret' ? (field.has_value ? 'Stored (hidden)' : 'Paste the token') : field.placeholder}
          />
        </Field>
      ))}
      {write.error ? <ErrorBanner error={write.error} /> : null}
      {result ? (
        <Note tone={result.ok ? 'ok' : 'warn'} data-testid="connect-result">
          <div className="font-semibold">{result.ok ? 'Connection confirmed' : 'Not connected'}</div>
          {result.message}
        </Note>
      ) : null}
      <Button type="submit" variant="primary" icon={<Plug className="h-3.5 w-3.5" />} loading={write.isPending} disabled={missing.length > 0}>
        {integration.status === 'connected' ? 'Save and check again' : 'Connect and check'}
      </Button>
    </form>
  )
}

function SettingsForm({ integration }: { integration: Integration }) {
  const settings = (integration.settings ?? {}) as { direction?: string; frequency?: string; record_types?: string[] }
  const [direction, setDirection] = useState(settings.direction ?? integration.directions[0] ?? 'inbound')
  const [frequency, setFrequency] = useState(settings.frequency ?? 'manual')
  const [types, setTypes] = useState<string[]>(settings.record_types ?? integration.record_types)
  const write = useWrite<void, Integration>(() => api.patch<Integration>(`/api/integrations/${integration.key}/settings`, { direction, frequency, record_types: types }), { success: 'Sync settings saved', successBody: () => integration.sync_note })
  const dirty = direction !== settings.direction || frequency !== settings.frequency || JSON.stringify(types) !== JSON.stringify(settings.record_types ?? integration.record_types)
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-3 xs:grid-cols-2">
        <Field label="Data direction">
          <Select value={direction} onChange={(e) => setDirection(e.target.value)} options={integration.directions.map((d) => ({ value: d, label: d === 'inbound' ? 'Inbound: read into EnterpriseOS' : 'Outbound: send from EnterpriseOS' }))} />
        </Field>
        <Field label="Frequency" hint={integration.sync_note}>
          <Select value={frequency} onChange={(e) => setFrequency(e.target.value)} options={(integration.frequencies ?? []).map((f) => ({ value: f, label: toLabel(f) }))} />
        </Field>
      </div>
      <div>
        <div className="mb-1 text-xs font-medium text-fg-2">Record types</div>
        <div className="flex flex-wrap gap-x-4 gap-y-1.5">
          {integration.record_types.map((type) => (
            <Checkbox key={type} checked={types.includes(type)} onChange={(on) => setTypes(on ? [...types, type] : types.filter((t) => t !== type))} label={toLabel(type)} />
          ))}
        </div>
      </div>
      {write.error ? <ErrorBanner error={write.error} /> : null}
      <Button loading={write.isPending} disabled={!dirty} onClick={() => write.mutate()}>
        Save settings
      </Button>
    </div>
  )
}

const runColumns: Column<SyncRun>[] = [
  { key: 'started_at', header: 'When', render: (r) => <span className="whitespace-nowrap">{dateTime(r.started_at)}</span> },
  { key: 'action', header: 'Action', render: (r) => <span className="flex flex-wrap items-center gap-1">{toLabel(r.action)}{isSimRun(r) ? <SimulatedBadge /> : null}</span> },
  { key: 'status', header: 'Result', format: 'status' },
  { key: 'records_created', header: 'Created', align: 'right', render: (r) => number(r.records_created) },
  { key: 'message', header: 'What happened', render: (r) => <span className="block min-w-[14rem] text-xs text-fg-2">{r.message}</span> },
]

function IntegrationDrawer({ connectorKey, onClose, onImport }: { connectorKey: string; onClose: () => void; onImport: () => void }) {
  const navigate = useNavigate()
  const [, setImport] = useImportParam()
  const query = useQuery({ queryKey: ['/api/integrations', connectorKey], queryFn: () => api.get<Integration>(`/api/integrations/${connectorKey}`) })
  const runs = useQuery({ queryKey: ['/api/integrations', connectorKey, 'sync-runs'], queryFn: () => api.get<SyncRun[]>(`/api/integrations/${connectorKey}/sync-runs`, { limit: 20 }) })
  const integration = query.data
  useAgentRecord(integration ? { record_type: 'integration', record_id: integration.key, label: integration.name } : null)
  const [message, setMessage] = useState<{ ok: boolean; simulated?: boolean; title: string; text: string; batchId?: string | null } | null>(null)
  const [confirm, setConfirm] = useState<'disconnect' | null>(null)
  const [removeRecords, setRemoveRecords] = useState(true)
  const simulate = useWrite<void, ConnectionOutcome>(() => api.post<ConnectionOutcome>(`/api/integrations/${connectorKey}/simulate`), { silent: true, onSuccess: (r) => setMessage({ ok: r.ok, simulated: true, title: r.ok ? 'Demo simulator started' : 'Simulator not started', text: r.message }) })
  const sync = useWrite<void, SyncOutcome>(() => api.post<SyncOutcome>(`/api/integrations/${connectorKey}/sync`), {
    silent: true,
    onSuccess: (r) => setMessage({ ok: r.ok, simulated: r.simulated, title: r.ok ? (r.simulated ? 'Simulated synchronisation finished' : 'Synchronisation finished') : 'Synchronisation failed', text: r.message, batchId: (r.batch as Row | null)?.id }),
  })
  const disconnect = useWrite<boolean, ConnectionOutcome>((remove) => api.post<ConnectionOutcome>(`/api/integrations/${connectorKey}/disconnect`, { remove_simulated_records: remove }), {
    silent: true,
    onSuccess: (r) => {
      setConfirm(null)
      setMessage({ ok: r.ok, title: r.ok ? 'Done' : 'Not changed', text: r.message })
    },
  })
  const busy = simulate.isPending || sync.isPending || disconnect.isPending
  const error = simulate.error ?? sync.error ?? disconnect.error
  return (
    <Drawer
      title={
        integration ? (
          <span className="flex items-center gap-2.5">
            <Lettermark initials={integration.initials} color={integration.color} size={30} />
            {integration.name}
          </span>
        ) : (
          'Integration'
        )
      }
      subtitle={integration ? `${integration.category} · ${toLabel(integration.auth)} authentication` : undefined}
      badge={integration ? <IntegrationStatus status={integration.status} /> : null}
      onClose={onClose}
      width={640}
    >
      <QueryView query={query}>
        {(i) => {
          const active = i.status === 'connected' || i.status === 'simulated'
          const simCount = i.simulated_record_count ?? 0
          const hasForm = (i.config_fields ?? []).length > 0
          return (
            <div className="space-y-4" data-testid="integration-detail" data-status={i.status}>
              <p className="text-sm text-fg-2">{i.description}</p>
              {i.status === 'simulated' ? (
                <Note tone="sim" icon={<FlaskConical className="h-4 w-4 text-sim" />}>
                  <div className="font-semibold">Simulated: nothing is connected</div>
                  {i.name} is not contacted. Synchronising loads {i.fixture_records} fixture records that carry a Simulated badge everywhere they appear.
                </Note>
              ) : (
                <Note tone={i.status === 'connected' ? 'ok' : i.status === 'error' ? 'danger' : 'info'}>
                  <div className="font-semibold">{statusLook(i.status).label}</div>
                  {i.status === 'error' && i.last_error ? i.last_error : i.working_mode}
                </Note>
              )}
              {error ? <ErrorBanner error={error} /> : null}
              {message ? (
                <Note tone={!message.ok ? 'warn' : message.simulated ? 'sim' : 'ok'} data-testid="integration-message">
                  <div className="font-semibold">{message.title}</div>
                  {message.text}
                  {message.batchId ? (
                    <div className="mt-1.5">
                      <Button size="sm" variant="primary" onClick={() => setImport(message.batchId ?? null)}>
                        Continue to column mapping
                      </Button>
                    </div>
                  ) : null}
                </Note>
              ) : null}

              {i.can_manage ? (
                <div className="flex flex-wrap gap-2" data-testid="integration-actions">
                  {active ? (
                    <Button variant="primary" icon={<RefreshCw className="h-3.5 w-3.5" />} loading={sync.isPending} disabled={busy} onClick={() => sync.mutate()} data-testid="sync-now">
                      {i.status === 'simulated' ? 'Run simulated sync' : 'Sync now'}
                    </Button>
                  ) : null}
                  {i.simulator_available && i.status !== 'simulated' && i.status !== 'connected' ? (
                    <Button icon={<FlaskConical className="h-3.5 w-3.5 text-sim" />} loading={simulate.isPending} disabled={busy} onClick={() => simulate.mutate()} data-testid="start-simulator">
                      Start demo simulator
                    </Button>
                  ) : null}
                  {i.file_import ? (
                    <Button variant="primary" icon={<FileUp className="h-3.5 w-3.5" />} onClick={onImport}>
                      Import a file
                    </Button>
                  ) : null}
                  {i.key === 'webhooks' ? (
                    <Button variant="primary" onClick={() => navigate('/integrations/webhooks')}>
                      Manage webhooks
                    </Button>
                  ) : null}
                  {active ? (
                    <Button variant="danger" icon={<Unplug className="h-3.5 w-3.5" />} disabled={busy} onClick={() => setConfirm('disconnect')} data-testid="disconnect">
                      {i.status === 'simulated' ? 'Stop simulator' : 'Disconnect'}
                    </Button>
                  ) : simCount > 0 ? (
                    <Button variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} loading={disconnect.isPending} disabled={busy} onClick={() => disconnect.mutate(true)} data-testid="remove-simulated">
                      Remove {simCount} simulated records
                    </Button>
                  ) : null}
                </div>
              ) : (
                <p className="text-xs text-fg-3">Only an administrator can connect, synchronise or disconnect integrations.</p>
              )}

              <Facts
                columns={3}
                items={[
                  { label: 'Connected since', value: i.connected_at ? dateTime(i.connected_at) : 'Not connected' },
                  { label: 'Last sync', value: i.last_sync_at ? dateTime(i.last_sync_at) : 'Never' },
                  { label: 'Simulated records', value: simCount > 0 ? <span className="flex flex-wrap items-center gap-1.5"><span className="nums">{simCount}</span><SimulatedBadge /></span> : 'None' },
                ]}
              />
              {simCount > 0 ? (
                <p className="text-xs text-fg-2">
                  {Object.entries((i.simulated_records ?? {}) as Record<string, number>)
                    .map(([type, count]) => `${count} ${toLabel(type).toLowerCase()}`)
                    .join(', ')}
                  . They are removed when you stop the simulator with the option ticked.
                </p>
              ) : null}

              {hasForm && i.can_manage ? (
                <DrawerSection title="Connection">
                  <ConnectForm integration={i} />
                </DrawerSection>
              ) : null}

              {(i.requires ?? []).length > 0 ? (
                <DrawerSection title={i.mode === 'simulated' ? 'A real connection would need' : 'A full live connection would need'}>
                  <ul className="list-disc space-y-0.5 pl-5 text-sm text-fg-2">
                    {(i.requires ?? []).map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                  {i.mode === 'simulated' ? <p className="mt-1.5 text-xs text-fg-3">This version does not include the real connector, so no connection is attempted. The demo simulator is the only mode.</p> : null}
                </DrawerSection>
              ) : null}

              <DrawerSection title="Access it uses">
                <div className="flex flex-wrap gap-1.5">
                  {i.permissions.map((p) => (
                    <Badge key={p}>{p}</Badge>
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-2">
                  <DirectionChips directions={i.directions} />
                  <span>Record types: {i.record_types.map((t) => toLabel(t).toLowerCase()).join(', ')}</span>
                </div>
              </DrawerSection>

              {i.can_manage ? (
                <DrawerSection title="Sync settings">
                  <SettingsForm integration={i} />
                </DrawerSection>
              ) : null}

              <DrawerSection title="Sync history">
                <QueryView query={runs} compact rows={3}>
                  {(list) => (list.length === 0 ? <p className="text-sm text-fg-3">No connection check or synchronisation has run yet.</p> : <DataTable<SyncRun> dense rows={list} rowKey={(r) => r.id} columns={runColumns} />)}
                </QueryView>
              </DrawerSection>
            </div>
          )
        }}
      </QueryView>
      {confirm && integration ? (
        <ConfirmDialog
          title={integration.status === 'simulated' ? `Stop the ${integration.name} simulator?` : `Disconnect ${integration.name}?`}
          body={
            <div className="space-y-2">
              {disconnect.error ? <ErrorBanner error={disconnect.error} /> : null}
              <p>{integration.status === 'simulated' ? 'The simulator is switched off.' : 'The stored connection settings are removed and the integration stops working.'}</p>
              {(integration.simulated_record_count ?? 0) > 0 ? <Checkbox checked={removeRecords} onChange={setRemoveRecords} label={`Remove the ${integration.simulated_record_count} simulated records it loaded`} /> : null}
            </div>
          }
          confirmLabel={integration.status === 'simulated' ? 'Stop simulator' : 'Disconnect'}
          danger
          busy={disconnect.isPending}
          onConfirm={() => disconnect.mutate(removeRecords && (integration.simulated_record_count ?? 0) > 0)}
          onClose={() => setConfirm(null)}
        />
      ) : null}
    </Drawer>
  )
}

/* ---------- imports ---------- */

function ImportsTab({ onImport }: { onImport: () => void }) {
  const [, setImport] = useImportParam()
  const query = useQuery({ queryKey: ['/api/imports'], queryFn: () => api.get<ImportBatch[]>('/api/imports') })
  const undo = useWrite<string, UndoResult>((id) => api.post<UndoResult>(`/api/imports/${id}/undo`), { success: 'Import undone', successBody: (r) => r.message })
  return (
    <PageBody>
      <Card pad={false}>
        <CardHeader
          className="p-4 pb-3"
          title="File and pull imports"
          hint="Every import can be reviewed and undone. Undo removes exactly the records that import created."
          actions={
            <Button variant="primary" icon={<FileUp className="h-3.5 w-3.5" />} onClick={onImport}>
              Import a file
            </Button>
          }
        />
        {undo.error ? <ErrorBanner error={undo.error} className="mx-4 mb-3" /> : null}
        <QueryView query={query}>
          {(list) =>
            list.length === 0 ? (
              <EmptyState title="No imports yet" body="Upload an Excel or CSV file to map its columns to invoices, expenses, employees, suppliers, customers, purchase orders or budgets." />
            ) : (
              <DataTable<ImportBatch>
                rows={list}
                rowKey={(r) => r.id}
                onRowClick={(r) => setImport(r.id)}
                columns={[
                  { key: 'filename', header: 'File', render: (r) => <span className="font-medium text-fg">{r.filename}</span> },
                  { key: 'record_type', header: 'Imported as', render: (r) => toLabel(r.record_type) },
                  { key: 'connector', header: 'Source', hideOnMobile: true, render: (r) => toLabel(r.connector) },
                  { key: 'created_at', header: 'Uploaded', hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{dateTime(r.created_at)}</span> },
                  { key: 'created_by_name', header: 'By', hideOnMobile: true },
                  { key: 'created_count', header: 'Created', format: 'number' },
                  { key: 'skipped_count', header: 'Skipped', format: 'number', hideOnMobile: true },
                  { key: 'error_count', header: 'Errors', format: 'number', hideOnMobile: true },
                  { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} text={r.status === 'staged' ? 'Staged, not imported' : undefined} /> },
                  {
                    key: 'undo',
                    header: '',
                    render: (r) =>
                      r.can_undo ? (
                        <Button
                          size="sm"
                          icon={<RotateCcw className="h-3.5 w-3.5" />}
                          loading={undo.isPending && undo.variables === r.id}
                          onClick={(e) => {
                            e.stopPropagation()
                            undo.mutate(r.id)
                          }}
                        >
                          Undo
                        </Button>
                      ) : null,
                  },
                ]}
              />
            )
          }
        </QueryView>
      </Card>
    </PageBody>
  )
}

/* ---------- webhooks ---------- */

function SecretDialog({ subscription, onClose }: { subscription: Subscription; onClose: () => void }) {
  const [copied, setCopied] = useState(false)
  return (
    <Dialog title={`Secret for ${subscription.name}`} onClose={onClose} width={520} footer={<Button variant="primary" onClick={onClose}>I have stored it</Button>}>
      <div className="space-y-3 text-sm">
        <Note tone="warn">This is the only time the secret is shown. Store it now; afterwards only its last characters are displayed.</Note>
        <div className="flex items-center gap-2">
          <code className="min-w-0 flex-1 break-all rounded-md border border-line bg-bg px-2.5 py-2 font-mono text-xs" data-testid="webhook-secret">
            {subscription.secret}
          </code>
          <Button
            icon={<Copy className="h-3.5 w-3.5" />}
            onClick={() => {
              void navigator.clipboard?.writeText(subscription.secret ?? '').then(() => setCopied(true))
            }}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        </div>
        {subscription.direction === 'inbound' ? (
          <p className="text-fg-2">
            Send events to <code className="break-all font-mono text-xs">{subscription.endpoint}</code> with the secret in the header <code className="font-mono text-xs">{subscription.token_header ?? 'X-Webhook-Token'}</code>.
          </p>
        ) : (
          <p className="text-fg-2">Outbound deliveries to {subscription.url} are signed with this secret.</p>
        )}
      </div>
    </Dialog>
  )
}

function SubscriptionForm({ meta, onClose, onCreated }: { meta: Subscriptions; onClose: () => void; onCreated: (s: Subscription) => void }) {
  const [direction, setDirection] = useState('outbound')
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [events, setEvents] = useState<string[]>([])
  const write = useWrite<void, Subscription>(() => api.post<Subscription>('/api/webhooks', { direction, name: name.trim(), url: direction === 'outbound' ? url.trim() : undefined, events }), { silent: true, onSuccess: onCreated })
  const available = direction === 'outbound' ? meta.outbound_events.map((e) => ({ event: e, description: '' })) : (meta.inbound_events as { event: string; description: string }[])
  const valid = name.trim() && events.length > 0 && (direction === 'inbound' || url.trim())
  return (
    <Dialog
      title="New webhook subscription"
      onClose={onClose}
      width={600}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={write.isPending} disabled={!valid} onClick={() => write.mutate()}>
            Create subscription
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-3 xs:grid-cols-2">
          <Field label="Direction" required>
            <Select
              value={direction}
              onChange={(e) => {
                setDirection(e.target.value)
                setEvents([])
              }}
              options={[
                { value: 'outbound', label: 'Outbound: send events to a URL' },
                { value: 'inbound', label: 'Inbound: receive events here' },
              ]}
            />
          </Field>
          <Field label="Name" required>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Accounting system" />
          </Field>
        </div>
        {direction === 'outbound' ? (
          <Field label="Target URL" required hint="A test event is posted on request; the subscription counts as verified only after a 2xx answer.">
            <Input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.org/hooks/enterpriseos" />
          </Field>
        ) : (
          <Note tone="info">An inbound endpoint and a secret token are generated. Records created by inbound events are written by a restricted integration identity and appear in the audit log.</Note>
        )}
        <div>
          <div className="mb-1 text-xs font-medium text-fg-2">Events</div>
          <div className="grid max-h-56 grid-cols-1 gap-1.5 overflow-y-auto rounded-md border border-line p-2.5 sm:grid-cols-2">
            {available.map((e) => (
              <div key={e.event} title={e.description || undefined}>
                <Checkbox checked={events.includes(e.event)} onChange={(on) => setEvents(on ? [...events, e.event] : events.filter((x) => x !== e.event))} label={<span className="font-mono text-xs">{e.event}</span>} />
                {e.description ? <div className="ml-6 text-xs text-fg-3">{e.description}</div> : null}
              </div>
            ))}
          </div>
        </div>
        {write.error ? <ErrorBanner error={write.error} /> : null}
      </div>
    </Dialog>
  )
}

function WebhooksTab() {
  const { can } = useSession()
  const manage = can('integrations.manage')
  const query = useQuery({ queryKey: ['/api/webhooks'], queryFn: () => api.get<Subscriptions>('/api/webhooks') })
  const [adding, setAdding] = useState(false)
  const [secret, setSecret] = useState<Subscription | null>(null)
  const [removing, setRemoving] = useState<Subscription | null>(null)
  const [detail, setDetail] = useState<WebhookDelivery | null>(null)
  const [tested, setTested] = useState<{ id: string; ok: boolean; message: string } | null>(null)
  const test = useWrite<string, { ok: boolean; message: string; subscription: Subscription }>((id) => api.post(`/api/webhooks/${id}/test`), { silent: true, onSuccess: (r) => setTested({ id: r.subscription.id, ok: r.ok, message: r.message }) })
  const rotate = useWrite<string, Subscription>((id) => api.post<Subscription>(`/api/webhooks/${id}/rotate-secret`), { silent: true, onSuccess: setSecret })
  const remove = useWrite<string, unknown>((id) => api.delete(`/api/webhooks/${id}`), { success: 'Subscription deleted', onSuccess: () => setRemoving(null) })
  const retry = useWrite<string, WebhookDelivery>((id) => api.post<WebhookDelivery>(`/api/webhooks/deliveries/${id}/retry`), { success: (d) => (d.status === 'delivered' ? 'Delivered on retry' : `Retry finished: ${toLabel(d.status).toLowerCase()}`), successBody: (d) => d.error ?? undefined })
  const deliveryColumns: Column<WebhookDelivery>[] = useMemo(
    () => [
      { key: 'created_at', header: 'When', render: (r) => <span className="whitespace-nowrap">{dateTime(r.created_at)}</span> },
      { key: 'direction', header: 'Direction', render: (r) => toLabel(r.direction) },
      { key: 'subscription', header: 'Subscription', hideOnMobile: true },
      { key: 'event', header: 'Event', render: (r) => <span className="font-mono text-xs">{r.event}</span> },
      { key: 'status', header: 'Status', render: (r) => <span className="flex flex-wrap items-center gap-1"><StatusBadge status={r.status} />{r.status_code ? <span className="nums text-xs text-fg-3">HTTP {r.status_code}</span> : null}</span> },
      { key: 'attempts', header: 'Attempts', format: 'number', hideOnMobile: true },
      { key: 'duration_ms', header: 'Time', align: 'right', hideOnMobile: true, render: (r) => (r.duration_ms === null || r.duration_ms === undefined ? '–' : duration(r.duration_ms)) },
      {
        key: 'retry',
        header: '',
        render: (r) =>
          manage && r.direction === 'outbound' && r.status !== 'delivered' ? (
            <Button
              size="sm"
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              loading={retry.isPending && retry.variables === r.id}
              onClick={(e) => {
                e.stopPropagation()
                retry.mutate(r.id)
              }}
            >
              Retry
            </Button>
          ) : null,
      },
    ],
    [manage, retry],
  )
  return (
    <PageBody>
      <Card pad={false}>
        <CardHeader
          className="p-4 pb-3"
          title="Webhook subscriptions"
          hint="Outbound: signed events posted to your endpoint. Inbound: endpoints that create records from other systems."
          actions={
            manage ? (
              <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                New subscription
              </Button>
            ) : null
          }
        />
        <QueryView query={query}>
          {(data) => (
            <>
              {test.error || rotate.error ? <ErrorBanner error={test.error ?? rotate.error} className="mx-4 mb-3" /> : null}
              {data.items.length === 0 ? (
                <EmptyState compact title="No subscriptions" body={manage ? 'Create one to send events out or to receive them.' : 'An administrator can create webhook subscriptions.'} />
              ) : (
                <ul className="divide-y divide-line border-t border-line">
                  {data.items.map((s) => (
                    <li key={s.id} className="px-4 py-3" data-testid="webhook-subscription">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-sm font-semibold text-fg">{s.name}</span>
                            <Badge tone="info">{toLabel(s.direction)}</Badge>
                            {s.direction === 'outbound' ? s.verified ? <Badge tone="ok">Verified by a 2xx answer</Badge> : <Badge tone="warn">Not verified yet</Badge> : null}
                            {s.active ? null : <Badge>Inactive</Badge>}
                            {s.last_status ? <span className="text-xs text-fg-3">last: {toLabel(s.last_status).toLowerCase()}</span> : null}
                          </div>
                          <div className="mt-0.5 break-all font-mono text-xs text-fg-2">{s.direction === 'outbound' ? s.url : s.endpoint}</div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {s.events.map((e) => (
                              <span key={e} className="rounded border border-line bg-bg px-1.5 py-px font-mono text-2xs text-fg-2">
                                {e}
                              </span>
                            ))}
                          </div>
                          <div className="mt-1 text-xs text-fg-3">Secret {s.secret_hint}</div>
                          {tested && tested.id === s.id ? (
                            <Note tone={tested.ok ? 'ok' : 'warn'} className="mt-2" data-testid="webhook-test-result">
                              {tested.message}
                            </Note>
                          ) : null}
                        </div>
                        {manage ? (
                          <div className="flex flex-wrap gap-1.5">
                            {s.direction === 'outbound' ? (
                              <Button size="sm" icon={<Send className="h-3.5 w-3.5" />} loading={test.isPending && test.variables === s.id} onClick={() => test.mutate(s.id)}>
                                Send test event
                              </Button>
                            ) : null}
                            <Button size="sm" icon={<KeyRound className="h-3.5 w-3.5" />} loading={rotate.isPending && rotate.variables === s.id} onClick={() => rotate.mutate(s.id)}>
                              Rotate secret
                            </Button>
                            <Button size="sm" variant="danger" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setRemoving(s)}>
                              Delete
                            </Button>
                          </div>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              <div className="border-t border-line bg-bg/60 px-4 py-2 text-xs text-fg-3">Signature: <span className="font-mono">{data.signature}</span></div>
              {adding ? (
                <SubscriptionForm
                  meta={data}
                  onClose={() => setAdding(false)}
                  onCreated={(s) => {
                    setAdding(false)
                    setSecret(s)
                  }}
                />
              ) : null}
            </>
          )}
        </QueryView>
      </Card>
      <Card pad={false}>
        <CardHeader className="p-4 pb-3" title="Delivery log" hint="Every outbound attempt and inbound event, with the answer it got. There is no automatic retry; failed deliveries can be retried by hand." />
        <ResourceTable<WebhookDelivery>
          path="/api/webhooks/deliveries"
          columns={deliveryColumns}
          rowKey={(r) => r.id}
          filters={[
            { key: 'direction', label: 'Direction', type: 'select', options: [{ value: 'outbound', label: 'Outbound' }, { value: 'inbound', label: 'Inbound' }] },
            { key: 'status', label: 'Status', type: 'select', options: [{ value: 'delivered', label: 'Delivered' }, { value: 'failed', label: 'Failed' }, { value: 'pending', label: 'Pending' }, { value: 'rejected', label: 'Rejected' }] },
          ]}
          passthrough={['subscription_id']}
          onRowClick={setDetail}
          empty={<EmptyState compact title="No deliveries yet" body="Deliveries appear here as soon as an event is sent or received." />}
        />
      </Card>
      {secret ? <SecretDialog subscription={secret} onClose={() => setSecret(null)} /> : null}
      {removing ? <ConfirmDialog title={`Delete ${removing.name}?`} body={<>{remove.error ? <ErrorBanner error={remove.error} className="mb-2" /> : null}The subscription stops sending or receiving events. Its delivery log is kept.</>} confirmLabel="Delete subscription" danger busy={remove.isPending} onConfirm={() => remove.mutate(removing.id)} onClose={() => setRemoving(null)} /> : null}
      {detail ? (
        <Drawer title={`Delivery ${detail.event}`} subtitle={`${toLabel(detail.direction)} · ${dateTime(detail.created_at)}`} badge={<StatusBadge status={detail.status} />} onClose={() => setDetail(null)} width={560}>
          <Facts
            columns={3}
            items={[
              { label: 'Subscription', value: detail.subscription ?? detail.subscription_id },
              { label: 'HTTP status', value: detail.status_code ?? '–' },
              { label: 'Attempts', value: number(detail.attempts) },
              { label: 'Delivered', value: detail.delivered_at ? dateTime(detail.delivered_at) : 'No' },
              { label: 'Time', value: detail.duration_ms === null || detail.duration_ms === undefined ? '–' : duration(detail.duration_ms) },
            ]}
          />
          {detail.error ? <Note tone="danger">{detail.error}</Note> : null}
          <DrawerSection title="Payload">
            <pre className="scroll-thin max-h-72 overflow-auto rounded-md border border-line bg-bg p-2.5 font-mono text-xs text-fg-2">{JSON.stringify(detail.payload, null, 2)}</pre>
          </DrawerSection>
          {detail.result ? (
            <DrawerSection title="Result">
              <pre className="scroll-thin max-h-56 overflow-auto rounded-md border border-line bg-bg p-2.5 font-mono text-xs text-fg-2">{JSON.stringify(detail.result, null, 2)}</pre>
            </DrawerSection>
          ) : null}
        </Drawer>
      ) : null}
    </PageBody>
  )
}

/* ---------- sync log ---------- */

function SyncLogTab() {
  const [, setImport] = useImportParam()
  const query = useQuery({ queryKey: ['/api/integrations/sync-runs'], queryFn: () => api.get<SyncRun[]>('/api/integrations/sync-runs', { limit: 200 }) })
  return (
    <PageBody>
      <Card pad={false}>
        <CardHeader className="p-4 pb-3" title="Sync log" hint="Connection checks and synchronisations across all integrations, newest first. Simulated runs are marked: they contact nothing." />
        <QueryView query={query}>
          {(list) =>
            list.length === 0 ? (
              <EmptyState title="Nothing has run yet" body="Connect an integration or start a simulator, then synchronise." icon={<Play className="h-4 w-4" />} />
            ) : (
              <DataTable<SyncRun>
                rows={list}
                rowKey={(r) => r.id}
                columns={[
                  { key: 'connector', header: 'Integration', render: (r) => <Link className="font-medium text-accent-text hover:underline" to={`/integrations?connector=${r.connector}`}>{r.connector_name ?? toLabel(r.connector)}</Link> },
                  ...runColumns.slice(0, 3),
                  { key: 'records_read', header: 'Read', align: 'right', hideOnMobile: true, render: (r) => number(r.records_read) },
                  { key: 'records_created', header: 'Created', align: 'right', render: (r) => number(r.records_created) },
                  { key: 'triggered_by', header: 'By', hideOnMobile: true },
                  { key: 'message', header: 'What happened', render: (r) => <span className="block min-w-[14rem] text-xs text-fg-2">{r.message}{r.batch_id ? <button type="button" className="ml-1.5 font-medium text-accent-text hover:underline" onClick={() => setImport(r.batch_id ?? null)}>Open import</button> : null}</span> },
                ]}
              />
            )
          }
        </QueryView>
      </Card>
    </PageBody>
  )
}

/* ---------- module ---------- */

export default function IntegrationsPage() {
  const [importId, setImport] = useImportParam()
  const [wizard, setWizard] = useState(false)
  const { tabs } = useModuleTabs([
    { to: '/integrations', label: 'Marketplace', end: true },
    { to: '/integrations/imports', label: 'Imports', permissions: ['imports.finance', 'imports.hr', 'imports.procurement'] },
    { to: '/integrations/webhooks', label: 'Webhooks', permissions: ['integrations.manage', 'integrations.view'] },
    { to: '/integrations/sync-log', label: 'Sync log' },
  ])
  const startImport = () => setWizard(true)
  return (
    <ModulePage title="Integrations" description="Connect EnterpriseOS to the systems around it, import files, and exchange events. Each card says exactly what works: a real connection, a labelled demo simulator, or nothing yet." module="integrations" tabs={tabs}>
      <Routes>
        <Route index element={<Marketplace onImport={startImport} />} />
        <Route path="imports" element={<ImportsTab onImport={startImport} />} />
        <Route path="webhooks" element={<WebhooksTab />} />
        <Route path="sync-log" element={<SyncLogTab />} />
        <Route path="*" element={<UnknownTab to="/integrations" label="Integrations" />} />
      </Routes>
      {wizard || importId ? (
        <ImportWizard
          key={importId ?? 'new'}
          batchId={importId}
          onBatch={(id) => {
            setWizard(false)
            setImport(id)
          }}
          onClose={() => {
            setWizard(false)
            setImport(null)
          }}
        />
      ) : null}
    </ModulePage>
  )
}
