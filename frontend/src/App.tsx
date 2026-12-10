import { lazy } from 'react'
import { Link, Route, Routes } from 'react-router-dom'
import { DockProvider } from './state/dock'
import { SessionProvider, useMe } from './state/session'
import AppShell from './shell/AppShell'
import SignIn from './shell/SignIn'
import { EmptyState, ErrorState } from './components/states'
import { Spinner } from './components/ui'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const AgentPage = lazy(() => import('./agent/AgentPage'))
const FinancePage = lazy(() => import('./pages/finance/FinancePage'))
const HrPage = lazy(() => import('./pages/hr/HrPage'))
const ProcurementPage = lazy(() => import('./pages/procurement/ProcurementPage'))
const OperationsPage = lazy(() => import('./pages/OperationsPage'))
const SalesPage = lazy(() => import('./pages/SalesPage'))
const ProjectsPage = lazy(() => import('./pages/ProjectsPage'))
const DocumentsPage = lazy(() => import('./pages/DocumentsPage'))
const IntegrationsPage = lazy(() => import('./pages/integrations/IntegrationsPage'))
const WorkflowsPage = lazy(() => import('./pages/workflows/WorkflowsPage'))
const ApprovalsPage = lazy(() => import('./pages/ApprovalsPage'))
const AuditPage = lazy(() => import('./pages/AuditPage'))
const AdminPage = lazy(() => import('./pages/AdminPage'))
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'))

function NotFound() {
  return (
    <EmptyState
      title="This page does not exist"
      body="The address does not match any area of EnterpriseOS."
      action={
        <Link to="/" className="text-sm font-medium text-accent-text hover:underline">
          Go to the dashboard
        </Link>
      }
    />
  )
}

export default function App() {
  const me = useMe()
  if (me.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner className="h-5 w-5" />
      </div>
    )
  }
  if (me.error) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <ErrorState error={me.error} onRetry={() => me.refetch()} />
      </div>
    )
  }
  if (!me.data) return <SignIn />
  return (
    <SessionProvider session={me.data} key={`${me.data.user.id}:${me.data.company.id}`}>
      <DockProvider>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<Dashboard />} />
            <Route path="agent" element={<AgentPage />} />
            <Route path="agent/:conversationId" element={<AgentPage />} />
            <Route path="finance/*" element={<FinancePage />} />
            <Route path="hr/*" element={<HrPage />} />
            <Route path="procurement/*" element={<ProcurementPage />} />
            <Route path="operations/*" element={<OperationsPage />} />
            <Route path="sales/*" element={<SalesPage />} />
            <Route path="projects/*" element={<ProjectsPage />} />
            <Route path="documents" element={<DocumentsPage />} />
            <Route path="documents/:id" element={<DocumentsPage />} />
            <Route path="integrations/*" element={<IntegrationsPage />} />
            <Route path="workflows/*" element={<WorkflowsPage />} />
            <Route path="approvals/*" element={<ApprovalsPage />} />
            <Route path="audit/*" element={<AuditPage />} />
            <Route path="admin/*" element={<AdminPage />} />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </DockProvider>
    </SessionProvider>
  )
}
