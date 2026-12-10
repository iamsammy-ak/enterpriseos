import { useState } from 'react'
import { Link, Route, Routes, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { CalendarPlus, ChevronDown, ChevronRight, FlaskConical, Plus, UserPlus } from 'lucide-react'
import { api } from '../../api/client'
import type { ActionOutcome, AttendanceReport, AttendanceRow, Candidate, Employee, EmployeeProfile, Headcount, LeaveBalance, LeaveRequest, OnLeave, Onboarding, Opening, Organisation, PayrollRun, PayrollRuns, PayrollSummary, Payslips, Pipeline, Row } from '../../api/types'
import { date, label as toLabel, money, month, number, percent } from '../../lib/format'
import { useAgentRecord } from '../../state/dock'
import { useOptions, useSession } from '../../state/session'
import { AskAboutRecord } from '../../agent/AgentDock'
import { BarList, ChartWithTable } from '../../components/charts'
import { DataTable, ResourceTable, useClientSort, type Column } from '../../components/DataTable'
import { FormDialog, numberOrUndefined, textOrUndefined } from '../../components/FormDialog'
import { ModulePage, UnknownTab, useModuleTabs } from '../../components/Module'
import { ApprovalSummary, ErrorBanner, useWrite } from '../../components/Outcome'
import { Drawer, DrawerSection } from '../../components/overlays'
import { EmptyState, QueryView } from '../../components/states'
import { Avatar, Badge, Button, Card, CardHeader, Checkbox, Facts, Meter, Note, PageBody, Select, SimulatedBadge, SourceBadge, Stat, StatusBadge, cx } from '../../components/ui'

const EMPLOYMENT_TYPES = ['full_time', 'part_time', 'contractor', 'intern'].map((v) => ({ value: v, label: toLabel(v) }))

/* ---------- directory ---------- */

const employeeColumns: Column<Employee>[] = [
  {
    key: 'name',
    header: 'Name',
    sortable: true,
    render: (r) => (
      <span className="flex min-w-[11rem] items-center gap-2">
        <Avatar name={r.name} size={24} />
        <span className="min-w-0">
          <span className="block truncate font-medium text-fg">{r.name}</span>
          <span className="block truncate text-xs text-fg-3">{r.email}</span>
        </span>
      </span>
    ),
  },
  { key: 'title', header: 'Title', sortable: true, render: (r) => <span className="block min-w-[9rem]">{r.title}</span> },
  { key: 'department', header: 'Department', sortable: true },
  { key: 'manager', header: 'Manager', hideOnMobile: true },
  { key: 'location', header: 'Location', sortable: true, hideOnMobile: true },
  { key: 'hire_date', header: 'Joined', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.hire_date)}</span> },
  { key: 'status', header: 'Status', render: (r) => <span className="flex gap-1"><StatusBadge status={r.status} /><SourceBadge row={r} /></span> },
]

function useEmployeeOptions(enabled: boolean) {
  const query = useQuery({
    queryKey: ['/api/hr/employees', 'options'],
    queryFn: () => api.get<{ items: Employee[] }>('/api/hr/employees', { page_size: 500, sort: 'name' }),
    enabled,
    staleTime: 60_000,
  })
  return (query.data?.items ?? []).map((e) => ({ value: e.id, label: `${e.name} (${e.title})` }))
}

function EmployeeForm({ onClose }: { onClose: () => void }) {
  const options = useOptions()
  const navigate = useNavigate()
  const managers = useEmployeeOptions(true)
  const write = useWrite<Record<string, string>, EmployeeProfile>(
    (v) =>
      api.post<EmployeeProfile>('/api/hr/employees', {
        name: v.name,
        email: v.email,
        title: v.title,
        department_id: v.department_id,
        manager_id: textOrUndefined(v.manager_id),
        location: textOrUndefined(v.location),
        employment_type: v.employment_type || 'full_time',
        hire_date: textOrUndefined(v.hire_date),
        salary: numberOrUndefined(v.salary),
      }),
    {
      success: (e) => `${e.name} added to the directory`,
      successBody: () => 'Active onboarding workflows start on this event; see Workflow Automation for their runs.',
      onSuccess: (e) => {
        onClose()
        navigate(`/hr/employees/${e.id}`)
      },
    },
  )
  return (
    <FormDialog
      title="Add an employee"
      description="Records a hire. Onboarding workflows that listen for new hires start automatically."
      fields={[
        { name: 'name', label: 'Full name', required: true },
        { name: 'email', label: 'Work email', type: 'email', required: true },
        { name: 'title', label: 'Job title', required: true },
        { name: 'department_id', label: 'Department', type: 'select', required: true, options: options.departments },
        { name: 'manager_id', label: 'Manager', type: 'select', options: managers, placeholder: 'Department head' },
        { name: 'location', label: 'Location', placeholder: 'Turin' },
        { name: 'employment_type', label: 'Employment type', type: 'select', options: EMPLOYMENT_TYPES, placeholder: 'Full time' },
        { name: 'hire_date', label: 'Start date', type: 'date', hint: 'Default: today' },
        { name: 'salary', label: 'Annual gross salary (EUR)', type: 'number', min: 0 },
      ]}
      submitLabel="Add employee"
      busy={write.isPending}
      error={write.error}
      onSubmit={(v) => write.mutate(v)}
      onClose={onClose}
    />
  )
}

function EmployeeDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { can } = useSession()
  const options = useOptions()
  const query = useQuery({ queryKey: ['/api/hr/employees', id], queryFn: () => api.get<EmployeeProfile>(`/api/hr/employees/${id}`) })
  const profile = query.data
  const [dialog, setDialog] = useState<'salary' | 'change' | null>(null)
  const managers = useEmployeeOptions(dialog === 'change')
  useAgentRecord(profile ? { record_type: 'employee', record_id: profile.id, label: profile.name } : null)
  const salary = useWrite<Record<string, string>, ActionOutcome>((v) => api.post<ActionOutcome>(`/api/hr/employees/${id}/salary-change`, { new_salary: numberOrUndefined(v.new_salary), reason: textOrUndefined(v.reason) }), { silent: true })
  const change = useWrite<Record<string, string>, ActionOutcome>(
    (v) => api.post<ActionOutcome>(`/api/hr/employees/${id}/change`, { title: textOrUndefined(v.title), department_id: textOrUndefined(v.department_id), manager_id: textOrUndefined(v.manager_id), location: textOrUndefined(v.location), employment_type: textOrUndefined(v.employment_type) }),
    { silent: true },
  )
  const onboarding = useWrite<void, { message: string }>(() => api.post<{ message: string }>(`/api/hr/onboarding/${id}`), { success: 'Onboarding checklist created', successBody: (r) => r.message })
  const manage = can('hr.manage')
  const personal = profile?.personal as Row | null | undefined
  const balance = profile?.leave_balance as Row | null | undefined
  return (
    <Drawer
      title={profile?.name ?? 'Employee'}
      subtitle={profile ? `${profile.title}, ${profile.department ?? ''}` : undefined}
      badge={profile ? <span className="flex gap-1"><StatusBadge status={profile.status} /><SourceBadge row={profile} /></span> : null}
      onClose={onClose}
      width={620}
      footer={
        profile ? (
          <>
            <AskAboutRecord />
            {manage ? (
              <>
                <Button loading={onboarding.isPending} onClick={() => onboarding.mutate()}>
                  Create onboarding checklist
                </Button>
                <Button onClick={() => setDialog('change')}>Propose record change</Button>
                <Button variant="primary" onClick={() => setDialog('salary')}>
                  Propose salary change
                </Button>
              </>
            ) : null}
          </>
        ) : null
      }
    >
      <QueryView query={query}>
        {(p) => (
          <>
            {onboarding.error ? <ErrorBanner error={onboarding.error} /> : null}
            <Facts
              items={[
                { label: 'Employee number', value: p.number ?? '–' },
                { label: 'Email', value: p.email },
                { label: 'Department', value: p.department ?? '–' },
                { label: 'Manager', value: p.manager_id ? <Link className="text-accent-text hover:underline" to={`/hr/employees/${p.manager_id}`}>{p.manager}</Link> : 'None' },
                { label: 'Location', value: p.location ?? '–' },
                { label: 'Employment type', value: toLabel(p.employment_type) },
                { label: 'Joined', value: date(p.hire_date) },
                ...(p.termination_date ? [{ label: 'Left', value: date(p.termination_date) }] : []),
              ]}
            />
            {(p.restricted ?? []).length > 0 ? (
              <Note tone="warn">
                <span className="font-medium">Restricted for your role:</span> {(p.restricted ?? []).map((r) => toLabel(r).toLowerCase()).join(', ')}. The server left these fields out of the profile.
              </Note>
            ) : null}
            {p.salary !== null && p.salary !== undefined ? (
              <DrawerSection title="Compensation">
                <Facts items={[{ label: 'Annual gross salary', value: <span className="nums font-semibold">{money(p.salary)}</span> }]} />
                <p className="mt-1 text-xs text-fg-3">A salary change is high risk: it is proposed here and applied only after approval.</p>
              </DrawerSection>
            ) : null}
            {personal ? (
              <DrawerSection title="Personal data">
                <Facts
                  items={[
                    { label: 'Date of birth', value: date(personal.birth_date) },
                    { label: 'Phone', value: personal.phone ?? '–' },
                    { label: 'Address', value: personal.address ?? '–' },
                    { label: 'National id', value: personal.national_id ?? '–' },
                    { label: 'Emergency contact', value: personal.emergency_contact ?? '–' },
                  ]}
                />
              </DrawerSection>
            ) : null}
            {balance ? (
              <DrawerSection title={`Leave, ${balance.year}`}>
                <Facts
                  columns={3}
                  items={[
                    { label: 'Entitled', value: `${number(balance.entitled)} days` },
                    { label: 'Carried over', value: `${number(balance.carried_over)} days` },
                    { label: 'Used', value: `${number(balance.used)} days` },
                    { label: 'Pending', value: `${number(balance.pending)} days` },
                    { label: 'Remaining', value: <span className="font-semibold">{number(balance.remaining)} days</span> },
                  ]}
                />
                {((p.upcoming_leave ?? []) as Row[]).length > 0 ? (
                  <ul className="mt-2 space-y-1 text-sm">
                    {((p.upcoming_leave ?? []) as Row[]).map((l) => (
                      <li key={l.id} className="flex flex-wrap items-center gap-2">
                        {date(l.start_date)} to {date(l.end_date)} <span className="text-fg-3">{number(l.days)} days, {toLabel(l.leave_type).toLowerCase()}</span> <StatusBadge status={l.status} />
                      </li>
                    ))}
                  </ul>
                ) : null}
              </DrawerSection>
            ) : null}
            {((p.direct_reports ?? []) as Row[]).length > 0 ? (
              <DrawerSection title={`Direct reports (${(p.direct_reports ?? []).length})`}>
                <ul className="grid gap-1 sm:grid-cols-2">
                  {((p.direct_reports ?? []) as Row[]).map((r) => (
                    <li key={r.id}>
                      <Link to={`/hr/employees/${r.id}`} className="flex items-center gap-2 rounded px-1 py-1 text-sm hover:bg-sunken">
                        <Avatar name={r.name} size={22} />
                        <span className="min-w-0">
                          <span className="block truncate text-fg">{r.name}</span>
                          <span className="block truncate text-xs text-fg-3">{r.title}</span>
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </DrawerSection>
            ) : null}
          </>
        )}
      </QueryView>
      {dialog === 'salary' && profile ? (
        <FormDialog
          title={`Propose a salary change for ${profile.name}`}
          description={profile.salary ? `Current annual gross salary: ${money(profile.salary)}.` : undefined}
          fields={[
            { name: 'new_salary', label: 'New annual gross salary (EUR)', type: 'number', required: true, min: 0 },
            { name: 'reason', label: 'Reason', type: 'textarea', required: true },
          ]}
          note="High risk: the change goes to the approval chain. The salary stays as it is until the request is approved."
          submitLabel="Submit for approval"
          busy={salary.isPending}
          error={salary.error}
          outcome={salary.outcome}
          onSubmit={(v) => salary.mutate(v)}
          onClose={() => setDialog(null)}
          width={480}
        />
      ) : null}
      {dialog === 'change' && profile ? (
        <FormDialog
          title={`Propose a record change for ${profile.name}`}
          description="Fill in only what should change."
          fields={[
            { name: 'title', label: 'Job title', placeholder: profile.title },
            { name: 'department_id', label: 'Department', type: 'select', options: options.departments, placeholder: 'No change' },
            { name: 'manager_id', label: 'Manager', type: 'select', options: managers, placeholder: 'No change' },
            { name: 'location', label: 'Location', placeholder: profile.location ?? '' },
            { name: 'employment_type', label: 'Employment type', type: 'select', options: EMPLOYMENT_TYPES, placeholder: 'No change' },
          ]}
          note="High risk: the change goes to the approval chain and is applied only after approval."
          submitLabel="Submit for approval"
          busy={change.isPending}
          error={change.error}
          outcome={change.outcome}
          onSubmit={(v) => change.mutate(v)}
          onClose={() => setDialog(null)}
        />
      ) : null}
    </Drawer>
  )
}

function Directory() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const options = useOptions()
  const { can } = useSession()
  const [adding, setAdding] = useState(false)
  const headcount = useQuery({ queryKey: ['/api/hr/headcount'], queryFn: () => api.get<Headcount>('/api/hr/headcount') })
  const locations = ((headcount.data?.by_location ?? []) as Row[]).map((l) => ({ value: String(l.location), label: String(l.location) }))
  return (
    <PageBody>
      {headcount.data ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
          <Stat label="Active employees" value={number(headcount.data.total)} />
          {((headcount.data.by_department ?? []) as Row[]).map((d) => (
            <Stat key={d.department_id} label={d.department} value={number(d.headcount)} />
          ))}
        </div>
      ) : null}
      <Card pad={false}>
        <ResourceTable<Employee>
          path="/api/hr/employees"
          columns={employeeColumns}
          rowKey={(r) => r.id}
          defaultSort={{ key: 'name', order: 'asc' }}
          exportPath="/api/hr/employees/export"
          passthrough={['manager_id', 'hired_from', 'hired_to']}
          onRowClick={(r) => navigate({ pathname: `/hr/employees/${r.id}`, search: params.toString() })}
          selectedKey={id}
          filters={[
            { key: 'q', label: 'Search', type: 'search', placeholder: 'Name, title or email' },
            { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
            { key: 'location', label: 'Location', type: 'select', options: locations },
            {
              key: 'status',
              label: 'Status',
              type: 'select',
              placeholder: 'Active employees',
              options: [
                { value: 'terminated', label: 'Leavers' },
                { value: 'all', label: 'Everyone' },
              ],
            },
          ]}
          summary={() => 'The directory never contains salary or personal data. Open a profile to see what your role may see.'}
          toolbar={
            can('hr.manage') ? (
              <Button variant="primary" icon={<UserPlus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Add employee
              </Button>
            ) : null
          }
        />
      </Card>
      {id ? <EmployeeDrawer id={id} onClose={() => navigate({ pathname: '/hr', search: params.toString() })} /> : null}
      {adding ? <EmployeeForm onClose={() => setAdding(false)} /> : null}
    </PageBody>
  )
}

/* ---------- organisation ---------- */

function TreeNode({ node, depth }: { node: Row; depth: number }) {
  const [open, setOpen] = useState(depth < 1)
  const reports = (node.reports ?? []) as Row[]
  return (
    <li>
      <div className="flex items-center gap-1.5 rounded py-1 hover:bg-sunken" style={{ paddingLeft: depth * 18 }}>
        {reports.length > 0 ? (
          <button type="button" aria-label={open ? `Collapse ${node.name}` : `Expand ${node.name}`} aria-expanded={open} className="rounded p-0.5 text-fg-3 hover:text-fg" onClick={() => setOpen((v) => !v)}>
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
        ) : (
          <span className="w-[18px]" />
        )}
        <Avatar name={node.name} size={22} />
        <Link to={`/hr/employees/${node.id}`} className="min-w-0 truncate text-sm font-medium text-fg hover:underline">
          {node.name}
        </Link>
        <span className="hidden min-w-0 truncate text-xs text-fg-3 sm:inline">{node.title}</span>
        {node.report_count ? <Badge className="ml-auto mr-1">{node.report_count} reports</Badge> : null}
      </div>
      {open && reports.length > 0 ? (
        <ul>
          {reports.map((child) => (
            <TreeNode key={child.id} node={child} depth={depth + 1} />
          ))}
        </ul>
      ) : null}
    </li>
  )
}

function OrganisationTab() {
  const org = useQuery({ queryKey: ['/api/hr/organisation'], queryFn: () => api.get<Organisation>('/api/hr/organisation') })
  const headcount = useQuery({ queryKey: ['/api/hr/headcount'], queryFn: () => api.get<Headcount>('/api/hr/headcount') })
  return (
    <PageBody>
      <QueryView query={org} rows={8}>
        {(d) => (
          <>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {(d.departments as Row[]).map((dep) => (
                <Card key={dep.id}>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-fg">{dep.name}</div>
                      <div className="text-xs text-fg-3">{dep.code}</div>
                    </div>
                    <div className="text-right">
                      <div className="nums text-xl font-semibold text-fg">{dep.headcount}</div>
                      <div className="text-xs text-fg-3">people</div>
                    </div>
                  </div>
                  <div className="mt-2 flex items-center gap-2 border-t border-line pt-2">
                    <Avatar name={dep.head} size={24} />
                    <div className="min-w-0 text-sm">
                      {dep.head_employee_id ? (
                        <Link to={`/hr/employees/${dep.head_employee_id}`} className="font-medium text-fg hover:underline">
                          {dep.head}
                        </Link>
                      ) : (
                        'No head assigned'
                      )}
                      <div className="truncate text-xs text-fg-3">{dep.head_title}</div>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
            <div className="grid gap-4 xl:grid-cols-2">
              <Card>
                <CardHeader title="Reporting structure" hint={`${d.headcount} active employees. Expand a person to see their reports.`} />
                <ul className="mt-2">
                  {(d.tree as Row[]).map((node) => (
                    <TreeNode key={node.id} node={node} depth={0} />
                  ))}
                </ul>
              </Card>
              <Card>
                <CardHeader title="Headcount by quarter" hint="People at the end of each quarter, with joiners and leavers." />
                <div className="mt-3">
                  <QueryView query={headcount} compact>
                    {(h) => (
                      <ChartWithTable
                        kind="bar"
                        data={h.quarters as Row[]}
                        xKey="label"
                        xLabel="Quarter"
                        series={[
                          { key: 'headcount', label: 'Headcount', format: 'number' },
                          { key: 'joined', label: 'Joined', format: 'number' },
                          { key: 'left', label: 'Left', format: 'number' },
                        ]}
                      />
                    )}
                  </QueryView>
                </div>
              </Card>
            </div>
          </>
        )}
      </QueryView>
    </PageBody>
  )
}

/* ---------- attendance ---------- */

function AttendanceTab() {
  const options = useOptions()
  const [period, setPeriod] = useState('this_month')
  const [department, setDepartment] = useState('')
  const report = useQuery({ queryKey: ['/api/hr/attendance/report', period, department], queryFn: () => api.get<AttendanceReport>('/api/hr/attendance/report', { period, department_id: department }) })
  const employees = useClientSort<Row>(report.data?.employees as Row[] | undefined, { key: 'attendance_rate', order: 'asc' })
  return (
    <PageBody>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-fg-2">{report.data ? `${report.data.period.label}: ${report.data.scope}.` : 'Attendance summary.'} Records are kept for the last 90 days.</p>
        <div className="flex flex-wrap gap-2">
          <Select aria-label="Period" className="w-auto" value={period} onChange={(e) => setPeriod(e.target.value)} options={options.periods.filter((p) => ['this_month', 'last_month', 'this_quarter'].includes(p.value))} />
          <Select aria-label="Department" className="w-auto" value={department} onChange={(e) => setDepartment(e.target.value)} options={options.departments} placeholder="All departments" />
        </div>
      </div>
      <QueryView query={report} rows={8}>
        {(d) => {
          const t = d.totals as Row
          return (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
                <Stat label="Attendance rate" value={percent(t.attendance_rate)} detail={`${number(t.employees)} ${t.employees === 1 ? 'person' : 'people'}`} />
                <Stat label="Days in the office" value={number(t.present)} />
                <Stat label="Remote days" value={number(t.remote)} />
                <Stat label="Leave days" value={number(t.on_leave)} />
                <Stat label="Sick days" value={number(t.sick)} />
                <Stat label="Unexplained absence" value={number(t.absent)} tone={t.absent > 0 ? 'danger' : undefined} detail={t.absent > 0 ? 'Days' : undefined} />
              </div>
              <div className="grid gap-4 xl:grid-cols-2">
                <Card pad={false}>
                  <div className="px-4 pt-4">
                    <CardHeader title="By department" />
                  </div>
                  <div className="mt-3">
                    <DataTable<Row>
                      dense
                      rows={d.departments as Row[]}
                      rowKey={(r) => String(r.department)}
                      columns={[
                        { key: 'department', header: 'Department' },
                        { key: 'employees', header: 'People', format: 'number' },
                        { key: 'present', header: 'Office', format: 'number' },
                        { key: 'remote', header: 'Remote', format: 'number' },
                        { key: 'on_leave', header: 'Leave', format: 'number', hideOnMobile: true },
                        { key: 'sick', header: 'Sick', format: 'number', hideOnMobile: true },
                        { key: 'absent', header: 'Absent', format: 'number' },
                        { key: 'attendance_rate', header: 'Rate', format: 'percent' },
                      ]}
                    />
                  </div>
                </Card>
                <Card pad={false}>
                  <div className="px-4 pt-4">
                    <CardHeader title="By employee" hint="Lowest attendance rate first." />
                  </div>
                  <div className="scroll-thin mt-3 max-h-[320px] overflow-y-auto">
                    <DataTable<Row>
                      dense
                      rows={employees.rows}
                      rowKey={(r) => String(r.employee_id)}
                      sort={employees.sort}
                      onSort={employees.setSort}
                      columns={[
                        { key: 'employee', header: 'Employee', sortable: true },
                        { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
                        { key: 'days', header: 'Days', format: 'number', sortable: true },
                        { key: 'hours', header: 'Hours', format: 'number', sortable: true, hideOnMobile: true },
                        { key: 'absent', header: 'Absent', format: 'number', sortable: true },
                        { key: 'attendance_rate', header: 'Rate', format: 'percent', sortable: true },
                      ]}
                    />
                  </div>
                </Card>
              </div>
            </>
          )
        }}
      </QueryView>
      <Card pad={false}>
        <div className="px-4 pt-4">
          <CardHeader title="Daily records" />
        </div>
        <ResourceTable<AttendanceRow>
          path="/api/hr/attendance"
          rowKey={(r) => r.id}
          defaultSort={{ key: 'date', order: 'desc' }}
          exportPath="/api/hr/attendance/export"
          passthrough={['employee_id']}
          summary={(page) => (page.scope ? `Showing ${page.scope}.` : null)}
          columns={[
            { key: 'date', header: 'Date', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.date)}</span> },
            { key: 'employee', header: 'Employee', sortable: true },
            { key: 'department', header: 'Department', hideOnMobile: true },
            { key: 'status', header: 'Status', sortable: true, format: 'status' },
            { key: 'check_in', header: 'In', hideOnMobile: true },
            { key: 'check_out', header: 'Out', hideOnMobile: true },
            { key: 'hours', header: 'Hours', format: 'number', sortable: true },
          ]}
          filters={[
            { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
            { key: 'status', label: 'Status', type: 'select', options: ['present', 'remote', 'on_leave', 'sick', 'absent'].map((v) => ({ value: v, label: toLabel(v) })) },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
          ]}
        />
      </Card>
    </PageBody>
  )
}

/* ---------- leave ---------- */

function LeaveDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['/api/hr/leave', id], queryFn: () => api.get<LeaveRequest>(`/api/hr/leave/${id}`) })
  const leave = query.data
  useAgentRecord(leave ? { record_type: 'leave_request', record_id: leave.id, label: leave.number } : null)
  return (
    <Drawer title={leave ? `Leave ${leave.number}` : 'Leave request'} subtitle={leave ? `${leave.employee ?? ''}${leave.employee_title ? `, ${leave.employee_title}` : ''}` : undefined} badge={leave ? <span className="flex gap-1"><StatusBadge status={leave.status} /><SourceBadge row={leave} /></span> : null} onClose={onClose} footer={<AskAboutRecord />}>
      <QueryView query={query}>
        {(l) => (
          <>
            <Facts
              items={[
                { label: 'Type', value: toLabel(l.leave_type) },
                { label: 'Days', value: number(l.days) },
                { label: 'From', value: date(l.start_date) },
                { label: 'To', value: date(l.end_date) },
                { label: 'Department', value: l.department ?? '–' },
                { label: 'Reason', value: l.reason ?? 'Not visible to your role, or not given' },
              ]}
            />
            <DrawerSection title="Approval">{l.approval ? <ApprovalSummary approval={l.approval} /> : <p className="text-sm text-fg-2">No approval request is attached to this record.</p>}</DrawerSection>
          </>
        )}
      </QueryView>
    </Drawer>
  )
}

function LeaveTab() {
  const options = useOptions()
  const { can } = useSession()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const selected = params.get('leave')
  const select = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('leave', id)
    else next.delete('leave')
    setParams(next, { replace: true })
  }
  const onLeave = useQuery({ queryKey: ['/api/hr/leave/on-leave'], queryFn: () => api.get<OnLeave>('/api/hr/leave/on-leave') })
  const balance = useQuery({ queryKey: ['/api/hr/leave/balance'], queryFn: () => api.get<LeaveBalance>('/api/hr/leave/balance') })
  const request = useWrite<Record<string, string>, ActionOutcome>(
    (v) => api.post<ActionOutcome>('/api/hr/leave', { start_date: v.start_date, end_date: textOrUndefined(v.end_date), leave_type: v.leave_type || 'annual', reason: textOrUndefined(v.reason) }),
    { silent: true },
  )
  return (
    <PageBody>
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title="On leave today" hint={onLeave.data ? `${date(onLeave.data.date)}: ${onLeave.data.count} ${onLeave.data.count === 1 ? 'person' : 'people'}, ${onLeave.data.scope}.` : undefined} />
          <div className="mt-3">
            <QueryView query={onLeave} compact>
              {(d) =>
                d.items.length === 0 ? (
                  <p className="text-sm text-fg-3">Nobody within your scope is on leave today.</p>
                ) : (
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {d.items.map((l) => (
                      <li key={l.id} className="flex items-center gap-2.5 rounded-md border border-line px-2.5 py-2">
                        <Avatar name={l.employee} size={28} />
                        <div className="min-w-0 text-sm">
                          <div className="truncate font-medium text-fg">{l.employee}</div>
                          <div className="truncate text-xs text-fg-3">
                            {l.department}, until {date(l.end_date)} ({toLabel(l.leave_type).toLowerCase()})
                          </div>
                        </div>
                      </li>
                    ))}
                  </ul>
                )
              }
            </QueryView>
          </div>
        </Card>
        <Card>
          <CardHeader title="My leave balance" hint={balance.data ? `${balance.data.employee}, ${balance.data.year}` : undefined} />
          <div className="mt-3">
            <QueryView query={balance} compact>
              {(b) => (
                <div>
                  <div className="nums text-2xl font-semibold text-fg">
                    {number(b.remaining)} <span className="text-sm font-normal text-fg-3">days remaining</span>
                  </div>
                  <div className="mt-2">
                    <Meter value={((b.used + b.pending) / Math.max(1, b.entitled + b.carried_over)) * 100} />
                  </div>
                  <div className="nums mt-2 text-xs text-fg-2">
                    {number(b.entitled)} entitled, {number(b.carried_over)} carried over, {number(b.used)} used, {number(b.pending)} pending
                  </div>
                </div>
              )}
            </QueryView>
          </div>
        </Card>
      </div>
      <Card pad={false}>
        <ResourceTable<LeaveRequest>
          path="/api/hr/leave"
          rowKey={(r) => r.id}
          defaultSort={{ key: 'start_date', order: 'desc' }}
          exportPath="/api/hr/leave/export"
          passthrough={['employee_id', 'on_date', 'date_from', 'date_to']}
          onRowClick={(r) => select(r.id)}
          selectedKey={selected}
          summary={(page) => (page.scope ? `Showing ${page.scope}.` : null)}
          columns={[
            { key: 'number', header: 'Number', render: (r) => <span className="whitespace-nowrap font-medium">{r.number}</span> },
            { key: 'employee', header: 'Employee', sortable: true },
            { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
            { key: 'leave_type', header: 'Type', render: (r) => toLabel(r.leave_type), hideOnMobile: true },
            { key: 'start_date', header: 'From', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.start_date)}</span> },
            { key: 'end_date', header: 'To', sortable: true, render: (r) => <span className="whitespace-nowrap">{date(r.end_date)}</span> },
            { key: 'days', header: 'Days', format: 'number', sortable: true },
            { key: 'status', header: 'Status', sortable: true, render: (r) => <span className="flex gap-1"><StatusBadge status={r.status} /><SourceBadge row={r} /></span> },
          ]}
          filters={[
            { key: 'status', label: 'Status', type: 'select', options: ['pending', 'approved', 'rejected', 'cancelled'].map((v) => ({ value: v, label: toLabel(v) })) },
            { key: 'leave_type', label: 'Type', type: 'select', options: options.leaveTypes },
            { key: 'department_id', label: 'Department', type: 'select', options: options.departments },
            { key: 'mine', label: 'Only mine', type: 'toggle' },
          ]}
          toolbar={
            can('hr.self') ? (
              <Button variant="primary" icon={<CalendarPlus className="h-3.5 w-3.5" />} onClick={() => setAdding(true)}>
                Request leave
              </Button>
            ) : null
          }
        />
      </Card>
      {selected ? <LeaveDrawer id={selected} onClose={() => select(null)} /> : null}
      {adding ? (
        <FormDialog
          title="Request leave"
          description="The request is yours and goes to your department manager for approval."
          fields={[
            { name: 'start_date', label: 'First day', type: 'date', required: true },
            { name: 'end_date', label: 'Last day', type: 'date', hint: 'Default: the first day' },
            { name: 'leave_type', label: 'Type', type: 'select', options: options.leaveTypes, placeholder: 'Annual' },
            { name: 'reason', label: 'Reason', type: 'textarea' },
          ]}
          submitLabel="Submit request"
          busy={request.isPending}
          error={request.error}
          outcome={request.outcome}
          onSubmit={(v) => request.mutate(v)}
          onClose={() => {
            setAdding(false)
            request.clearOutcome()
            request.reset()
          }}
          width={480}
        />
      ) : null}
    </PageBody>
  )
}

/* ---------- recruitment ---------- */

function RecruitmentTab() {
  const { can } = useSession()
  const options = useOptions()
  const pipeline = useQuery({ queryKey: ['/api/hr/recruitment/pipeline'], queryFn: () => api.get<Pipeline>('/api/hr/recruitment/pipeline') })
  const move = useWrite<{ id: string; stage: string }, Candidate>((v) => api.post<Candidate>(`/api/hr/recruitment/candidates/${v.id}/move`, { stage: v.stage }), {
    success: (c) => `${c.name} moved to ${toLabel(c.stage).toLowerCase()}`,
  })
  const manage = can('hr.manage')
  const openings = (pipeline.data?.openings ?? []).map((o) => ({ value: o.id, label: o.title }))
  return (
    <PageBody>
      <QueryView query={pipeline} rows={6}>
        {(d) => (
          <>
            <div className="grid gap-4 xl:grid-cols-3">
              <Card>
                <CardHeader title="Candidates by stage" hint={`${d.candidates} candidates for ${d.open_positions} open positions.`} />
                <div className="mt-3">
                  <BarList items={(d.stages as Row[]).map((s) => ({ key: s.stage, label: toLabel(s.stage), value: s.count }))} />
                </div>
              </Card>
              <Card pad={false} className="xl:col-span-2">
                <div className="px-4 pt-4">
                  <CardHeader title="Job openings" />
                </div>
                <div className="mt-3">
                  <DataTable<Opening>
                    dense
                    rows={d.openings}
                    rowKey={(r) => r.id}
                    columns={[
                      { key: 'title', header: 'Opening', render: (r) => <span className="block min-w-[10rem]"><span className="font-medium">{r.title}</span><span className="block text-xs text-fg-3">{r.number}</span></span> },
                      { key: 'department', header: 'Department' },
                      { key: 'hiring_manager', header: 'Hiring manager', hideOnMobile: true },
                      { key: 'days_open', header: 'Open for', format: 'days' },
                      { key: 'candidate_count', header: 'Candidates', format: 'number' },
                      { key: 'stages', header: 'In interview or offer', align: 'right', hideOnMobile: true, render: (r) => number((r.candidates?.interview ?? 0) + (r.candidates?.offer ?? 0)) },
                      { key: 'status', header: 'Status', format: 'status' },
                    ]}
                  />
                </div>
              </Card>
            </div>
          </>
        )}
      </QueryView>
      {pipeline.error ? null : (
        <Card pad={false}>
          <div className="px-4 pt-4">
            <CardHeader title="Candidates" hint={manage ? 'Change the stage to move a candidate through the pipeline.' : undefined} />
          </div>
          {move.error ? <div className="px-4 pt-3"><ErrorBanner error={move.error} /></div> : null}
          <ResourceTable<Candidate>
            path="/api/hr/recruitment/candidates"
            rowKey={(r) => r.id}
            columns={[
              { key: 'name', header: 'Candidate', render: (r) => <span className="block min-w-[9rem]"><span className="font-medium">{r.name}</span><span className="block text-xs text-fg-3">{r.email}</span></span> },
              { key: 'opening', header: 'Opening' },
              { key: 'channel', header: 'Channel', hideOnMobile: true, render: (r) => (r.agency ? `Agency: ${r.agency}` : toLabel(r.channel)) },
              { key: 'applied_date', header: 'Applied', sortable: true, hideOnMobile: true, render: (r) => <span className="whitespace-nowrap">{date(r.applied_date)}</span> },
              { key: 'rating', header: 'Rating', align: 'right', hideOnMobile: true, render: (r) => (r.rating ? `${r.rating} of 5` : '–') },
              {
                key: 'stage',
                header: 'Stage',
                render: (r) =>
                  manage ? (
                    <Select aria-label={`Stage of ${r.name}`} className="w-auto min-w-[8rem]" value={r.stage} disabled={move.isPending} onChange={(e) => move.mutate({ id: r.id, stage: e.target.value })} options={options.candidateStages} />
                  ) : (
                    <StatusBadge status={r.stage} />
                  ),
              },
            ]}
            filters={[
              { key: 'q', label: 'Search', type: 'search', placeholder: 'Candidate name' },
              { key: 'opening_id', label: 'Opening', type: 'select', options: openings },
              { key: 'stage', label: 'Stage', type: 'select', options: options.candidateStages },
            ]}
          />
        </Card>
      )}
    </PageBody>
  )
}

/* ---------- payroll ---------- */

function PayrollRunDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['/api/hr/payroll/runs', id], queryFn: () => api.get<PayrollRun>(`/api/hr/payroll/runs/${id}`) })
  const run = query.data
  const payslips = useClientSort<Row>(run?.payslips as Row[] | undefined, { key: 'employee', order: 'asc' })
  return (
    <Drawer title={run ? `Payroll run ${month(run.period)}` : 'Payroll run'} subtitle={run ? `Pay date ${date(run.pay_date)}, ${run.employee_count} employees` : undefined} badge={run ? <span className="flex gap-1"><StatusBadge status={run.status} /><SimulatedBadge /></span> : null} onClose={onClose} width={680}>
      <QueryView query={query}>
        {(r) => (
          <>
            <Note tone="sim" icon={<FlaskConical className="h-4 w-4 text-sim" />}>
              {r.note ?? 'Simulated administrative module: the run is a record only and nothing is paid.'}
            </Note>
            <Facts
              columns={3}
              items={[
                { label: 'Gross', value: <span className="nums">{money(r.gross_total)}</span> },
                { label: 'Employer cost', value: <span className="nums">{money(r.employer_cost_total)}</span> },
                { label: 'Net', value: <span className="nums">{money(r.net_total)}</span> },
              ]}
            />
            <DrawerSection title="By department">
              <DataTable<Row>
                dense
                rows={(r.by_department ?? []) as Row[]}
                rowKey={(x) => String(x.department)}
                columns={[
                  { key: 'department', header: 'Department' },
                  { key: 'employees', header: 'People', format: 'number' },
                  { key: 'gross', header: 'Gross', format: 'currency' },
                  { key: 'employer_cost', header: 'Employer cost', format: 'currency' },
                  { key: 'net', header: 'Net', format: 'currency' },
                ]}
              />
            </DrawerSection>
            {(r.payslips ?? []).length > 0 ? (
              <DrawerSection title={`Payslips (${(r.payslips ?? []).length})`}>
                <div className="scroll-thin max-h-[320px] overflow-y-auto rounded-md border border-line">
                  <DataTable<Row>
                    dense
                    rows={payslips.rows}
                    rowKey={(x) => String(x.id)}
                    sort={payslips.sort}
                    onSort={payslips.setSort}
                    columns={[
                      { key: 'employee', header: 'Employee', sortable: true },
                      { key: 'department', header: 'Department', sortable: true, hideOnMobile: true },
                      { key: 'gross', header: 'Gross', format: 'currency', sortable: true },
                      { key: 'deductions', header: 'Deductions', format: 'currency', hideOnMobile: true },
                      { key: 'net', header: 'Net', format: 'currency', sortable: true },
                    ]}
                  />
                </div>
              </DrawerSection>
            ) : null}
          </>
        )}
      </QueryView>
    </Drawer>
  )
}

function PayrollTab() {
  const { can } = useSession()
  const options = useOptions()
  const canRead = can('payroll.read')
  const [period, setPeriod] = useState('last_12_months')
  const [selected, setSelected] = useState<string | null>(null)
  const [preparing, setPreparing] = useState(false)
  const summary = useQuery({ queryKey: ['/api/hr/payroll/summary', period], queryFn: () => api.get<PayrollSummary>('/api/hr/payroll/summary', { period }), enabled: canRead })
  const runs = useQuery({ queryKey: ['/api/hr/payroll/runs'], queryFn: () => api.get<PayrollRuns>('/api/hr/payroll/runs'), enabled: canRead })
  const payslips = useQuery({ queryKey: ['/api/hr/payroll/my-payslips'], queryFn: () => api.get<Payslips>('/api/hr/payroll/my-payslips'), enabled: can('hr.self') })
  const prepare = useWrite<Record<string, string>, PayrollRun>((v) => api.post<PayrollRun>('/api/hr/payroll/runs', { period: textOrUndefined(v.period) }), {
    success: (r) => `Draft payroll run for ${month(r.period)} prepared`,
    successBody: () => 'A record only: nothing is paid.',
    onSuccess: (r) => {
      setPreparing(false)
      setSelected(r.id)
    },
  })
  return (
    <PageBody>
      <Note tone="sim" icon={<FlaskConical className="h-4 w-4 text-sim" />}>
        <span className="font-semibold">Simulated administrative module.</span> {runs.data?.note ?? payslips.data?.note ?? 'Payroll runs and payslips are calculated records only. No payment is executed and no bank or payroll provider is contacted.'}
      </Note>
      {canRead ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-fg-2">{summary.data ? `${toLabel(summary.data.period.label)}: ${summary.data.runs} runs.` : 'Payroll totals.'}</p>
            <div className="flex gap-2">
              <Select aria-label="Period" className="w-auto" value={period} onChange={(e) => setPeriod(e.target.value)} options={options.periods} />
              {can('payroll.manage') ? (
                <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setPreparing(true)}>
                  Prepare draft run
                </Button>
              ) : null}
            </div>
          </div>
          <QueryView query={summary} rows={6}>
            {(d) => (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <Stat label="Gross pay" value={money(d.gross_total)} />
                  <Stat label="Employer cost" value={money(d.employer_cost_total)} />
                  <Stat label="Net pay" value={money(d.net_total)} />
                </div>
                <div className="grid gap-4 xl:grid-cols-2">
                  <Card>
                    <CardHeader title="Payroll by month" />
                    <div className="mt-3">
                      <ChartWithTable
                        kind="bar"
                        data={(d.monthly as Row[]).map((m) => ({ ...m, label: month(m.period) }))}
                        xKey="label"
                        xLabel="Month"
                        series={[
                          { key: 'gross', label: 'Gross', format: 'currency' },
                          { key: 'employer_cost', label: 'Employer cost', format: 'currency' },
                        ]}
                      />
                    </div>
                  </Card>
                  <Card>
                    <CardHeader title="Employer cost by department" />
                    <div className="mt-3">
                      <BarList format="currency" items={(d.by_department as Row[]).map((r) => ({ key: r.department, label: r.department, value: r.employer_cost, detail: `${r.employees} people, gross ${money(r.gross)}` }))} />
                    </div>
                  </Card>
                </div>
              </>
            )}
          </QueryView>
          <Card pad={false}>
            <div className="px-4 pt-4">
              <CardHeader title="Payroll runs" hint="Open a run for totals by department and its payslips." />
            </div>
            <div className="mt-3">
              <QueryView query={runs} compact>
                {(d) => (
                  <DataTable<PayrollRun>
                    rows={d.items}
                    rowKey={(r) => r.id}
                    onRowClick={(r) => setSelected(r.id)}
                    selectedKey={selected}
                    columns={[
                      { key: 'period', header: 'Month', render: (r) => <span className="whitespace-nowrap font-medium">{month(r.period)}</span> },
                      { key: 'pay_date', header: 'Pay date', format: 'date', hideOnMobile: true },
                      { key: 'employee_count', header: 'Employees', format: 'number' },
                      { key: 'gross_total', header: 'Gross', format: 'currency' },
                      { key: 'employer_cost_total', header: 'Employer cost', format: 'currency', hideOnMobile: true },
                      { key: 'net_total', header: 'Net', format: 'currency', hideOnMobile: true },
                      { key: 'status', header: 'Status', render: (r) => <span className="flex gap-1"><StatusBadge status={r.status} /><SimulatedBadge /></span> },
                    ]}
                  />
                )}
              </QueryView>
            </div>
          </Card>
        </>
      ) : (
        <Note tone="warn">Payroll totals and runs are restricted for your role (permission payroll.read). You can see your own payslips below.</Note>
      )}
      {can('hr.self') ? (
        <Card pad={false}>
          <div className="px-4 pt-4">
            <CardHeader title="My payslips" hint="Your own simulated payslips." actions={<SimulatedBadge />} />
          </div>
          <div className="mt-3">
            <QueryView query={payslips} compact>
              {(d) =>
                d.items.length === 0 ? (
                  <EmptyState compact title="No payslips" body="There are no payslips for you in this company." />
                ) : (
                  <DataTable<Row>
                    dense
                    rows={d.items as Row[]}
                    rowKey={(r) => String(r.id)}
                    columns={[
                      { key: 'period', header: 'Month', render: (r) => month(r.period) },
                      { key: 'pay_date', header: 'Pay date', format: 'date' },
                      { key: 'gross', header: 'Gross', format: 'currency' },
                      { key: 'deductions', header: 'Deductions', format: 'currency' },
                      { key: 'net', header: 'Net', format: 'currency' },
                    ]}
                  />
                )
              }
            </QueryView>
          </div>
        </Card>
      ) : null}
      {selected ? <PayrollRunDrawer id={selected} onClose={() => setSelected(null)} /> : null}
      {preparing ? (
        <FormDialog
          title="Prepare a draft payroll run"
          description="Calculates a draft run for one month from the current salaries."
          fields={[{ name: 'period', label: 'Month', type: 'month', hint: 'Default: the current month' }]}
          note="Simulated administrative module: the run is a record only. Nothing is paid."
          submitLabel="Prepare draft run"
          busy={prepare.isPending}
          error={prepare.error}
          onSubmit={(v) => prepare.mutate(v)}
          onClose={() => setPreparing(false)}
          width={440}
        />
      ) : null}
    </PageBody>
  )
}

/* ---------- onboarding ---------- */

function OnboardingTab() {
  const query = useQuery({ queryKey: ['/api/hr/onboarding'], queryFn: () => api.get<Onboarding>('/api/hr/onboarding') })
  const toggle = useWrite<{ id: string; done: boolean }, unknown>((v) => api.post(`/api/hr/onboarding/tasks/${v.id}/complete`, { done: v.done }), { silent: true })
  return (
    <PageBody>
      {toggle.error ? <ErrorBanner error={toggle.error} /> : null}
      <QueryView query={query} rows={6}>
        {(d) =>
          d.items.length === 0 ? (
            <Card>
              <EmptyState title="No onboarding checklists" body={`There are no recent joiners with a checklist within your scope (${d.scope}). HR creates a checklist from an employee profile.`} />
            </Card>
          ) : (
            <>
              <p className="text-sm text-fg-2">Onboarding checklists of recent joiners: {d.scope}.</p>
              <div className="grid gap-4 xl:grid-cols-2">
                {(d.items as Row[]).map((item) => (
                  <Card key={item.employee_id}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <Avatar name={item.employee} size={32} />
                        <div>
                          <Link to={`/hr/employees/${item.employee_id}`} className="text-sm font-semibold text-fg hover:underline">
                            {item.employee}
                          </Link>
                          <div className="text-xs text-fg-3">
                            {item.title}, {item.department}. Joined {date(item.hire_date)}.
                          </div>
                        </div>
                      </div>
                      <div className="w-32 text-right">
                        <div className="nums text-sm font-medium text-fg">
                          {item.done} of {item.total} done
                        </div>
                        <Meter value={item.progress_pct} tone={item.overdue > 0 ? 'warn' : 'ok'} />
                        {item.overdue > 0 ? <div className="mt-0.5 text-xs text-warn">{item.overdue} overdue</div> : null}
                      </div>
                    </div>
                    <ul className="mt-3 space-y-1.5 border-t border-line pt-3">
                      {(item.tasks as Row[]).map((task) => (
                        <li key={task.id} className="flex items-start justify-between gap-2">
                          <Checkbox
                            checked={task.status === 'done'}
                            disabled={toggle.isPending}
                            onChange={(done) => toggle.mutate({ id: task.id, done })}
                            label={<span className={cx(task.status === 'done' && 'text-fg-3 line-through')}>{task.title}</span>}
                          />
                          <span className="shrink-0 whitespace-nowrap text-xs text-fg-3">
                            {toLabel(task.owner_department)}, due {date(task.due_date)} {task.overdue ? <Badge tone="warn">Overdue</Badge> : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </Card>
                ))}
              </div>
            </>
          )
        }
      </QueryView>
    </PageBody>
  )
}

/* ---------- module ---------- */

export default function HrPage() {
  const { tabs } = useModuleTabs([
    { to: '/hr', label: 'Directory', end: true, permissions: ['directory.read'] },
    { to: '/hr/organisation', label: 'Organisation', permissions: ['directory.read'] },
    { to: '/hr/attendance', label: 'Attendance', permissions: ['hr.self', 'hr.team.read', 'hr.records.read'] },
    { to: '/hr/leave', label: 'Leave', permissions: ['hr.self', 'hr.team.read', 'hr.records.read'] },
    { to: '/hr/recruitment', label: 'Recruitment', permissions: ['hr.records.read', 'hr.team.read'] },
    { to: '/hr/payroll', label: 'Payroll', permissions: ['payroll.read', 'hr.self'] },
    { to: '/hr/onboarding', label: 'Onboarding', permissions: ['hr.self', 'hr.team.read', 'hr.records.read'] },
  ])
  const directoryActive = useDirectoryActive()
  return (
    <ModulePage
      title="Human Resources"
      description="Directory, organisation, attendance, leave, recruitment, payroll overview and onboarding. Sensitive fields are filtered by the server for each role."
      module="hr"
      tabs={tabs.map((t) => (t.to === '/hr' ? { ...t, active: directoryActive } : t))}
    >
      <Routes>
        <Route index element={<Directory />} />
        <Route path="employees/:id" element={<Directory />} />
        <Route path="organisation" element={<OrganisationTab />} />
        <Route path="attendance" element={<AttendanceTab />} />
        <Route path="leave" element={<LeaveTab />} />
        <Route path="recruitment" element={<RecruitmentTab />} />
        <Route path="payroll" element={<PayrollTab />} />
        <Route path="onboarding" element={<OnboardingTab />} />
        <Route path="*" element={<UnknownTab to="/hr" label="Human Resources" />} />
      </Routes>
    </ModulePage>
  )
}

/** True on /hr and /hr/employees/...: keeps the Directory tab highlighted while a profile is open. */
function useDirectoryActive(): boolean {
  const params = useParams()
  const rest = params['*'] ?? ''
  return rest === '' || rest.startsWith('employees')
}
