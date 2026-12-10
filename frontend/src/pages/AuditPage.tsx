import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ShieldAlert, ShieldCheck } from 'lucide-react'
import { api } from '../api/client'
import type { AuditEntry, AuditFilters, AuditVerify, Row } from '../api/types'
import { dateTime, label as toLabel, number } from '../lib/format'
import { useSession } from '../state/session'
import { ResourceTable, type Column, type FilterDef } from '../components/DataTable'
import { ModulePage } from '../components/Module'
import { Drawer, DrawerSection } from '../components/overlays'
import { ErrorState } from '../components/states'
import { Badge, Button, Card, Facts, Note, PageBody, SimulatedBadge, StatusBadge } from '../components/ui'

function ChannelBadge({ channel }: { channel: string }) {
  if (channel === 'agent') return <Badge tone="violet">Agent</Badge>
  if (channel === 'ui') return <Badge>Screen</Badge>
  return <Badge tone="info">{toLabel(channel)}</Badge>
}

function ResultBadge({ result }: { result: string }) {
  if (result === 'simulated') return <SimulatedBadge />
  return <StatusBadge status={result} />
}

/** What an action read or touched, as the backend recorded it: counts, identifiers or a short list. */
export function DataAccessed({ value }: { value: unknown }): ReactNode {
  if (value === null || value === undefined || value === '') return <p className="text-sm text-fg-3">Nothing was recorded for this entry.</p>
  if (Array.isArray(value)) {
    if (value.length === 0) return <p className="text-sm text-fg-3">Nothing was read.</p>
    return (
      <ul className="list-disc space-y-0.5 pl-5 text-sm text-fg-2">
        {value.map((item, i) => (
          <li key={i} className="break-words">
            {typeof item === 'object' && item !== null ? Object.entries(item as Row).map(([k, v]) => `${toLabel(k)}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join(' · ') : String(item)}
          </li>
        ))}
      </ul>
    )
  }
  if (typeof value === 'object') {
    return (
      <Facts
        columns={2}
        items={Object.entries(value as Row).map(([key, v]) => ({
          label: toLabel(key),
          value: Array.isArray(v) ? (v.length === 0 ? 'None' : v.map((x) => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join(', ')) : typeof v === 'object' && v !== null ? <code className="break-all font-mono text-xs">{JSON.stringify(v)}</code> : typeof v === 'number' ? number(v) : String(v),
        }))}
      />
    )
  }
  return <p className="break-words text-sm text-fg-2">{String(value)}</p>
}

function EntryDrawer({ entry, onClose }: { entry: AuditEntry; onClose: () => void }) {
  const row = entry as Row
  return (
    <Drawer title={`Audit entry ${entry.seq}`} subtitle={`${entry.action} · ${dateTime(entry.timestamp)}`} badge={<ResultBadge result={entry.result} />} onClose={onClose} width={600}>
      <div className="space-y-4" data-testid="audit-detail">
        <Facts
          columns={3}
          items={[
            { label: 'Who', value: entry.user_name ?? entry.user_id ?? 'System' },
            { label: 'Role', value: toLabel(entry.role) },
            { label: 'Through', value: <ChannelBadge channel={entry.channel} /> },
            { label: 'Module', value: toLabel(entry.module) },
            { label: 'Action', value: <code className="font-mono text-xs">{entry.action}</code> },
            { label: 'Tool', value: entry.tool ? <code className="font-mono text-xs">{entry.tool}</code> : '–' },
            { label: 'Record', value: entry.record_label ?? entry.record_id ?? '–' },
            { label: 'Record type', value: toLabel(entry.record_type) },
            { label: 'Approval status', value: entry.approval_status ? <StatusBadge status={entry.approval_status} /> : '–' },
          ]}
        />
        {entry.detail ? <Note tone={entry.result === 'denied' || entry.result === 'failed' ? 'danger' : entry.result === 'simulated' ? 'sim' : 'info'}>{entry.detail}</Note> : null}
        {entry.request_text ? (
          <DrawerSection title="Request, as typed">
            <blockquote className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-fg">{entry.request_text}</blockquote>
          </DrawerSection>
        ) : null}
        {entry.plan && entry.plan.length > 0 ? (
          <DrawerSection title="Plan the agent followed">
            <ol className="list-decimal space-y-0.5 pl-5 text-sm text-fg-2" data-testid="audit-plan">
              {entry.plan.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
          </DrawerSection>
        ) : null}
        <DrawerSection title="Data accessed">
          <DataAccessed value={entry.data_accessed} />
        </DrawerSection>
        <DrawerSection title="Tamper evidence">
          <Facts
            columns={1}
            items={[
              { label: 'Entry hash', value: <code className="break-all font-mono text-xs">{entry.hash}</code> },
              { label: 'Previous entry hash', value: <code className="break-all font-mono text-xs">{String(row.prev_hash ?? '–')}</code> },
            ]}
          />
          <p className="mt-1.5 text-xs text-fg-3">Each entry is hashed together with the one before it, so a changed or removed entry breaks the chain.</p>
        </DrawerSection>
      </div>
    </Drawer>
  )
}

const columns: Column<AuditEntry>[] = [
  { key: 'timestamp', header: 'When', sortable: true, render: (r) => <span className="whitespace-nowrap">{dateTime(r.timestamp)}</span> },
  { key: 'user_name', header: 'Who', sortable: true, sortKey: 'user', render: (r) => <span className="block min-w-[8rem]">{r.user_name ?? 'System'}<span className="block text-xs text-fg-3">{toLabel(r.role)}</span></span> },
  { key: 'channel', header: 'Through', hideOnMobile: true, render: (r) => <ChannelBadge channel={r.channel} /> },
  { key: 'module', header: 'Module', sortable: true, hideOnMobile: true, render: (r) => toLabel(r.module) },
  { key: 'action', header: 'Action', sortable: true, render: (r) => <span className="block min-w-[10rem]"><code className="font-mono text-xs text-fg">{r.action}</code>{r.record_label ? <span className="block text-xs text-fg-2">{r.record_label}</span> : null}</span> },
  { key: 'detail', header: 'Detail', hideOnMobile: true, render: (r) => <span className="line-clamp-2 block min-w-[12rem] max-w-[28rem] text-xs text-fg-2">{r.request_text ? `"${r.request_text}"` : r.detail}</span> },
  { key: 'result', header: 'Result', sortable: true, render: (r) => <span className="flex flex-wrap gap-1"><ResultBadge result={r.result} />{r.approval_status ? <StatusBadge status={r.approval_status} /> : null}</span> },
]

export default function AuditPage() {
  const { can } = useSession()
  const filtersQuery = useQuery({ queryKey: ['/api/audit/filters'], queryFn: () => api.get<AuditFilters>('/api/audit/filters'), staleTime: 60_000 })
  const [entry, setEntry] = useState<AuditEntry | null>(null)
  const [verifying, setVerifying] = useState(false)
  const verify = useQuery({ queryKey: ['/api/audit/verify'], queryFn: () => api.get<AuditVerify>('/api/audit/verify'), enabled: verifying, gcTime: 0, staleTime: 0 })
  const f = filtersQuery.data
  const filters: FilterDef[] = [
    { key: 'q', label: 'Search', type: 'search', placeholder: 'Action, record or request text' },
    { key: 'user_id', label: 'User', type: 'select', options: ((f?.users ?? []) as { id: string; name: string }[]).map((u) => ({ value: u.id, label: u.name })) },
    { key: 'module', label: 'Module', type: 'select', options: (f?.modules ?? []).map((m) => ({ value: m, label: toLabel(m) })) },
    { key: 'result', label: 'Result', type: 'select', options: (f?.results ?? []).map((m) => ({ value: m, label: toLabel(m) })) },
    { key: 'channel', label: 'Through', type: 'select', options: (f?.channels ?? []).map((m) => ({ value: m, label: m === 'ui' ? 'Screen' : toLabel(m) })) },
    { key: 'date_from', label: 'From', type: 'date' },
    { key: 'date_to', label: 'To', type: 'date' },
  ]
  const scope = can('audit.read_all') ? 'All entries of the company.' : can('audit.read_finance') ? 'Finance entries and your own actions.' : 'Your own actions only.'
  return (
    <ModulePage
      title="Audit Logs"
      description="Who did what, through which channel, with which result. Agent actions keep the request as typed, the plan and the data they read."
      module="audit"
      actions={
        can('audit.verify') ? (
          <Button
            icon={<ShieldCheck className="h-3.5 w-3.5" />}
            loading={verify.isFetching}
            onClick={() => {
              if (verifying) void verify.refetch()
              else setVerifying(true)
            }}
            data-testid="verify-chain"
          >
            Verify chain
          </Button>
        ) : null
      }
    >
      <PageBody>
        {verifying && verify.error ? <ErrorState error={verify.error} compact /> : null}
        {verifying && verify.data ? (
          verify.data.ok ? (
            <Note tone="ok" icon={<ShieldCheck className="h-4 w-4 text-ok" />} data-testid="verify-result">
              <div className="font-semibold">The audit chain is intact</div>
              {number(verify.data.entries_checked)} entries checked. Last hash <code className="break-all font-mono text-xs">{verify.data.last_hash}</code>
            </Note>
          ) : (
            <Note tone="danger" icon={<ShieldAlert className="h-4 w-4 text-danger" />} data-testid="verify-result">
              <div className="font-semibold">The audit chain is broken</div>
              {number(verify.data.entries_checked)} entries checked. <code className="break-all font-mono text-xs">{JSON.stringify(verify.data.problem)}</code>
            </Note>
          )
        ) : null}
        <Card pad={false}>
          <ResourceTable<AuditEntry>
            path="/api/audit"
            columns={columns}
            rowKey={(r) => r.id}
            filters={filters}
            passthrough={['record_type', 'record_id']}
            defaultSort={{ key: 'timestamp', order: 'desc' }}
            pageSize={50}
            exportPath="/api/audit/export"
            onRowClick={setEntry}
            selectedKey={entry?.id}
            summary={(page) => `${scope} ${number(page.total)} entries match.`}
          />
        </Card>
      </PageBody>
      {entry ? <EntryDrawer entry={entry} onClose={() => setEntry(null)} /> : null}
    </ModulePage>
  )
}
