import type { components } from './schema'

type S = components['schemas']

/** A loosely typed object from an endpoint whose OpenAPI schema is an open dictionary. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any>

export type SessionInfo = S['SessionInfo']
export type UserInfo = S['UserInfo']
export type DemoUser = S['DemoUser']
export type CompanyBrief = S['CompanyBrief']
export type Company = S['Company']
export type Meta = S['Meta']
export type Health = S['Health']
export type Dashboard = S['Dashboard']
export type DashboardKpi = S['DashboardKpi']
export type Widget = S['Widget']
export type Notification = S['Notification']
export type NotificationList = S['NotificationList']
export type SearchResults = S['SearchResults']
export type PeriodInfo = S['PeriodInfo']

export type ActionOutcome = S['ActionOutcome']
export type Approval = S['Approval']
export type ApprovalStep = S['ApprovalStep']
export type ApprovalCounts = S['ApprovalCounts']
export type Policy = S['Policy']
export type AuditEntry = S['AuditEntry']
export type AuditFilters = S['AuditFilters']
export type AuditVerify = S['AuditVerify']

export type Invoice = S['Invoice']
export type Expense = S['Expense']
export type BudgetLine = S['BudgetLine']
export type BudgetList = S['BudgetList']
export type BudgetVsActual = S['BudgetVsActual']
export type LedgerEntry = S['LedgerEntry']
export type TrialBalance = S['TrialBalance']
export type FinanceOverview = S['FinanceOverview']
export type FinancialReport = S['FinancialReport']
export type Ageing = S['Ageing']
export type DepartmentSpending = S['DepartmentSpending']

export type Employee = S['Employee']
export type EmployeeProfile = S['EmployeeProfile']
export type Organisation = S['Organisation']
export type Headcount = S['Headcount']
export type LeaveRequest = S['LeaveRequest']
export type LeaveBalance = S['LeaveBalance']
export type OnLeave = S['OnLeave']
export type AttendanceRow = S['AttendanceRow']
export type AttendanceReport = S['AttendanceReport']
export type Opening = S['Opening']
export type Candidate = S['Candidate']
export type Pipeline = S['Pipeline']
export type PayrollRun = S['PayrollRun']
export type PayrollRuns = S['PayrollRuns']
export type PayrollSummary = S['PayrollSummary']
export type Payslips = S['Payslips']
export type Onboarding = S['Onboarding']

export type Supplier = S['Supplier']
export type Quotation = S['Quotation']
export type Comparison = S['Comparison']
export type Requisition = S['Requisition']
export type PurchaseOrder = S['PurchaseOrder']
export type Delivery = S['enterpriseos__api__schemas__Delivery']
export type CatalogItem = S['CatalogItem']
export type ProcurementOverview = S['ProcurementOverview']
export type SpendAnalysis = S['SpendAnalysis']

export type Project = S['Project']
export type ProjectList = S['ProjectList']
export type Task = S['Task']
export type Allocations = S['Allocations']
export type OpsKpis = S['Kpis']
export type DepartmentPerformance = S['DepartmentPerformance']
export type Bottlenecks = S['Bottlenecks']
export type WeeklyReport = S['WeeklyReport']

export type Customer = S['Customer']
export type Deal = S['Deal']
export type SalesPipeline = S['SalesPipeline']
export type Forecast = S['Forecast']
export type DocumentRecord = S['Document']

export type Integration = S['Integration']
export type IntegrationOverview = S['IntegrationOverview']
export type ConnectionOutcome = S['ConnectionOutcome']
export type SyncOutcome = S['SyncOutcome']
export type SyncRun = S['SyncRun']
export type ImportBatch = S['ImportBatch']
export type ImportPreview = S['ImportPreview']
export type ImportResult = S['ImportResult']
export type UndoResult = S['UndoResult']
export type Subscription = S['Subscription']
export type Subscriptions = S['Subscriptions']
export type WebhookDelivery = S['enterpriseos__api__integrations__Delivery']

export type Workflow = S['Workflow']
export type WorkflowRun = S['WorkflowRun']
export type Graph = S['Graph']

export type AdminUser = S['AdminUser']
export type PermissionMatrix = S['PermissionMatrix']
export type Autonomy = S['Autonomy']
export type SystemInfo = S['SystemInfo']
export type ModelStatus = S['ModelStatus']

export type Conversation = S['Conversation']
export type AgentMessage = S['Message']
export type AgentRun = S['Run']
export type AgentStage = S['Stage']
export type ToolCall = S['ToolCall'] & { link?: string | null }
export type AgentReply = S['Reply']
export type RunResult = S['RunResult']
export type Attachment = S['Attachment']
export type Suggestions = S['Suggestions']
export type ToolCatalogue = S['ToolCatalogue']
export type PageContext = S['PageContext']

export interface Page<T> {
  items: T[]
  total: number
  page?: number
  page_size?: number
  totals?: Record<string, number> | null
  scope?: string | null
  scope_label?: string | null
}

/* ---- Agent result blocks (the backend documents these in docs/AGENT.md) ---- */

export type ValueFormat = 'number' | 'currency' | 'percent' | 'text' | 'days' | 'date' | 'status'

export interface KpisBlock {
  type: 'kpis'
  title?: string | null
  items: { label: string; value: number | string | null; format?: ValueFormat; detail?: string | null; tone?: string | null }[]
}

export interface TableColumn {
  key: string
  label: string
  type?: ValueFormat
}

export interface TableBlock {
  type: 'table'
  title?: string | null
  columns: TableColumn[]
  rows: Row[]
  row_count?: number
  total_rows?: number
  truncated?: boolean
  totals?: Record<string, number> | null
  link?: string | null
  note?: string | null
}

export interface ChartBlock {
  type: 'chart'
  title?: string | null
  kind: 'bar' | 'line' | 'area' | 'stacked_bar'
  x_key: string
  series: { key: string; label: string; format?: ValueFormat }[]
  data: Row[]
}

export interface ComparisonCriterion {
  key: string
  label: string
  direction?: string
  weight?: number
  unit?: string
  format?: ValueFormat
}

export interface ComparisonItem {
  id: string
  number?: string
  name: string
  supplier_id?: string
  title?: string
  valid_until?: string
  values: Record<string, number | string | null>
  scores: Record<string, number>
  total_score: number
  rank: number
  recommended: boolean
}

export interface ComparisonBlock {
  type: 'comparison'
  title?: string | null
  criteria: ComparisonCriterion[]
  items: ComparisonItem[]
  weights: Record<string, number>
  recommendation?: { quotation_id?: string; number?: string; name?: string; total_score?: number; reasons?: string[] } | null
  price_basis?: string | null
  note?: string | null
  link?: string | null
}

export interface RecordBlock {
  type: 'record'
  title: string
  record_type?: string
  id?: string
  number?: string | null
  status?: string | null
  fields: { label: string; value: unknown; format?: ValueFormat }[]
  link?: string | null
  simulated?: boolean
}

export interface ReportBlock {
  type: 'report'
  title: string
  markdown?: string
  downloads?: { label: string; format: string; url: string }[]
  sections?: { heading: string; text?: string | null; table?: TableBlock | null }[]
}

export interface NoticeBlock {
  type: 'notice'
  tone: 'info' | 'success' | 'warning' | 'error' | 'simulated' | 'denied'
  title?: string | null
  text?: string | null
  link?: string | null
}

export interface PreviewApproval {
  required?: boolean
  policy_rule?: string | null
  steps?: { approver_role?: string; role_name?: string; escalated_from?: string | null; approvers?: string[] }[]
  auto_approved?: boolean
  blocked?: boolean
  note?: string | null
}

export interface ActionPreviewBlock {
  type: 'action_preview'
  title: string
  summary?: string
  tool?: string
  tool_title?: string
  risk?: string
  fields?: { label: string; value: unknown; format?: ValueFormat }[]
  lines?: TableBlock | null
  approval?: PreviewApproval | null
  warnings?: string[]
  confirmation?: { run_id: string; token: string; expires_at: string } | null
}

export interface ApprovalStatusBlock {
  type: 'approval_status'
  request_id?: string
  number?: string
  status: string
  title?: string
  amount?: number | null
  policy_rule?: string | null
  auto_approved?: boolean
  waiting_for?: string[]
  waiting_for_role?: string | null
  steps?: {
    position: number
    role?: string
    role_name?: string
    approvers?: string[]
    status: string
    escalated_from?: string | null
    decided_by?: string | null
    decided_by_name?: string | null
    decided_at?: string | null
    comment?: string | null
  }[]
  link?: string | null
}

export interface QuestionBlock {
  type: 'question'
  prompt: string
  field: string
  options?: { label: string; value: unknown; description?: string }[]
  free_text?: boolean
}

export type ResultBlock =
  | KpisBlock
  | TableBlock
  | ChartBlock
  | ComparisonBlock
  | RecordBlock
  | ReportBlock
  | NoticeBlock
  | ActionPreviewBlock
  | ApprovalStatusBlock
  | QuestionBlock
