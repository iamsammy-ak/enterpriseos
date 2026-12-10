import {
  Activity,
  Banknote,
  Bot,
  Briefcase,
  ClipboardCheck,
  FileText,
  FolderKanban,
  Handshake,
  LayoutDashboard,
  Plug,
  ScrollText,
  Settings,
  ShoppingCart,
  Users,
  Workflow,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  key: string
  label: string
  to: string
  icon: LucideIcon
  /** The role can use the area when it holds any of these. Empty: every signed-in user. */
  permissions: string[]
  /** The module name sent to the agent as page context. */
  module: string
  lockedReason: string
}

/** The fourteen areas, in the order of the product brief. */
export const NAV: NavItem[] = [
  { key: 'dashboard', label: 'Executive Dashboard', to: '/', icon: LayoutDashboard, permissions: [], module: 'dashboard', lockedReason: '' },
  { key: 'agent', label: 'Universal AI Agent', to: '/agent', icon: Bot, permissions: ['agent.use'], module: 'agent', lockedReason: 'Needs the permission agent.use' },
  {
    key: 'finance',
    label: 'Finance',
    to: '/finance',
    icon: Banknote,
    permissions: ['finance.read', 'finance.dept.read', 'finance.ap_po.read', 'expenses.submit'],
    module: 'finance',
    lockedReason: 'Needs a finance permission',
  },
  { key: 'hr', label: 'Human Resources', to: '/hr', icon: Users, permissions: ['directory.read'], module: 'hr', lockedReason: 'Needs the permission directory.read' },
  {
    key: 'procurement',
    label: 'Procurement',
    to: '/procurement',
    icon: ShoppingCart,
    permissions: ['procurement.read', 'procurement.dept.read', 'procurement.requisition'],
    module: 'procurement',
    lockedReason: 'Needs a procurement permission',
  },
  { key: 'operations', label: 'Operations', to: '/operations', icon: Activity, permissions: ['operations.read'], module: 'operations', lockedReason: 'Needs the permission operations.read' },
  { key: 'sales', label: 'Sales & CRM', to: '/sales', icon: Handshake, permissions: ['sales.read', 'sales.manage'], module: 'sales', lockedReason: 'Needs the permission sales.read or sales.manage' },
  { key: 'projects', label: 'Projects', to: '/projects', icon: FolderKanban, permissions: ['projects.read'], module: 'projects', lockedReason: 'Needs the permission projects.read' },
  { key: 'documents', label: 'Documents', to: '/documents', icon: FileText, permissions: ['documents.read'], module: 'documents', lockedReason: 'Needs the permission documents.read' },
  { key: 'integrations', label: 'Integrations', to: '/integrations', icon: Plug, permissions: ['integrations.view'], module: 'integrations', lockedReason: 'Needs the permission integrations.view' },
  { key: 'workflows', label: 'Workflow Automation', to: '/workflows', icon: Workflow, permissions: ['workflows.view'], module: 'workflows', lockedReason: 'Needs the permission workflows.view' },
  {
    key: 'approvals',
    label: 'Approvals',
    to: '/approvals',
    icon: ClipboardCheck,
    permissions: ['approvals.request', 'approvals.decide', 'approvals.read_all'],
    module: 'approvals',
    lockedReason: 'Needs an approvals permission',
  },
  {
    key: 'audit',
    label: 'Audit Logs',
    to: '/audit',
    icon: ScrollText,
    permissions: ['audit.read_own', 'audit.read_dept', 'audit.read_finance', 'audit.read_hr', 'audit.read_procurement', 'audit.read_all'],
    module: 'audit',
    lockedReason: 'Needs an audit permission',
  },
  { key: 'admin', label: 'Administration', to: '/admin', icon: Settings, permissions: ['admin.manage'], module: 'admin', lockedReason: 'Only administrators (permission admin.manage)' },
]

export const MODULE_ICONS: Record<string, LucideIcon> = {
  finance: Banknote,
  hr: Users,
  procurement: ShoppingCart,
  operations: Activity,
  sales: Handshake,
  projects: FolderKanban,
  documents: FileText,
  integrations: Plug,
  workflows: Workflow,
  approvals: ClipboardCheck,
  audit: ScrollText,
  admin: Settings,
  platform: LayoutDashboard,
  cross: Briefcase,
  knowledge: FileText,
  agent: Bot,
  dashboard: LayoutDashboard,
}

/** Maps a path to the module the agent should receive as context. */
export function moduleForPath(pathname: string): string {
  if (pathname === '/' || pathname === '') return 'dashboard'
  const first = pathname.split('/')[1] ?? ''
  const item = NAV.find((n) => n.to === `/${first}`)
  return item?.module ?? 'dashboard'
}

export function navLabel(module: string): string {
  return NAV.find((n) => n.module === module)?.label ?? module
}
