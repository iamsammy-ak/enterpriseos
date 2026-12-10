import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { useSession } from '../state/session'
import { AskAgent } from '../agent/AgentDock'
import { PageHeader, RouteTabs, type TabItem } from './ui'
import { NoAccess } from './states'

export interface TabDef {
  to: string
  label: string
  end?: boolean
  /** Any one of these lets the role use the tab. Empty: everyone who can open the module. */
  permissions?: string[]
  count?: number | null
}

/** Marks the tabs the role cannot use; the backend still decides on every request. */
export function useModuleTabs(defs: TabDef[]): { tabs: TabItem[]; firstAllowed: string | null; allowed: (to: string) => boolean } {
  const { can } = useSession()
  const tabs = defs.map<TabItem>((def) => {
    const ok = !def.permissions || def.permissions.length === 0 || can(...def.permissions)
    return { to: def.to, label: def.label, end: def.end, count: def.count, locked: ok ? null : `Not available to your role. Needs ${def.permissions?.join(' or ')}.` }
  })
  const firstAllowed = tabs.find((t) => !t.locked)?.to ?? null
  return { tabs, firstAllowed, allowed: (to: string) => !tabs.find((t) => t.to === to)?.locked }
}

export function ModulePage({ title, description, module, tabs, actions, children }: { title: string; description?: ReactNode; module: string; tabs?: TabItem[]; actions?: ReactNode; children: ReactNode }) {
  return (
    <div>
      <PageHeader
        title={title}
        description={description}
        actions={
          <>
            {actions}
            <AskAgent module={module} />
          </>
        }
      >
        {tabs && tabs.length > 0 ? <RouteTabs tabs={tabs} /> : null}
      </PageHeader>
      {children}
    </div>
  )
}

/** Index route of a module: the first tab the role may use. */
export function TabRedirect({ to, fallback }: { to: string | null; fallback?: ReactNode }) {
  if (!to) return <>{fallback ?? <NoAccess message="Your role cannot use any section of this area." />}</>
  return <Navigate to={to} replace />
}
