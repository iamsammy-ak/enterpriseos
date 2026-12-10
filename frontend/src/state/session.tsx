import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { ApiError, api, setUnauthenticatedHandler } from '../api/client'
import type { Health, Meta, SessionInfo } from '../api/types'

interface SessionValue {
  session: SessionInfo
  /** Display only: the backend decides. True when the user holds any of the permissions. */
  can: (...permissions: string[]) => boolean
  signOut: () => Promise<void>
  refresh: () => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession must be used inside SessionGate')
  return value
}

/** Returns null while not signed in instead of throwing (for components that also render on the sign-in screen). */
export function useOptionalSession(): SessionValue | null {
  return useContext(SessionContext)
}

/** Replaces the signed-in session and drops every answer cached for the previous user or company. */
export function resetSession(client: QueryClient, session: SessionInfo | null) {
  client.setQueryData(['me'], session)
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' && query.queryKey[0] !== 'demo-users' && query.queryKey[0] !== 'health' })
}

export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api.get<SessionInfo>('/api/auth/me')
      } catch (error) {
        if (error instanceof ApiError && error.isUnauthenticated) return null
        throw error
      }
    },
    staleTime: 60_000,
    retry: false,
  })
}

export function SessionProvider({ session, children }: { session: SessionInfo; children: ReactNode }) {
  const client = useQueryClient()
  useEffect(() => {
    setUnauthenticatedHandler(() => client.setQueryData(['me'], null))
    return () => setUnauthenticatedHandler(null)
  }, [client])
  const signOut = useCallback(async () => {
    await api.post('/api/auth/logout')
    resetSession(client, null)
  }, [client])
  const refresh = useCallback(async () => {
    await client.invalidateQueries()
  }, [client])
  const value = useMemo<SessionValue>(() => {
    const set = new Set(session.permissions)
    return { session, can: (...permissions: string[]) => permissions.some((p) => set.has(p)), signOut, refresh }
  }, [session, signOut, refresh])
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: () => api.get<Meta>('/api/meta'), staleTime: 5 * 60_000 })
}

export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/api/health'), staleTime: 30_000 })
}

/** Select options from the meta endpoint. */
export function useOptions() {
  const meta = useMeta().data
  return useMemo(() => {
    const list = (values: string[] | undefined) => (values ?? []).map((v) => ({ value: v, label: v.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) }))
    return {
      departments: (meta?.departments ?? []).map((d) => ({ value: String(d.id), label: String(d.name) })),
      periods: (meta?.periods ?? []).map((p) => ({ value: String(p.key), label: String(p.label).replace(/^./, (c) => c.toUpperCase()) })),
      invoiceStatuses: list(meta?.invoice_statuses),
      expenseStatuses: list(meta?.expense_statuses),
      expenseCategories: list(meta?.expense_categories),
      revenueCategories: list(meta?.revenue_categories),
      leaveTypes: list(meta?.leave_types),
      poStatuses: list(meta?.po_statuses),
      requisitionStatuses: list(meta?.requisition_statuses),
      taskStatuses: list(meta?.task_statuses),
      dealStages: list(meta?.deal_stages),
      candidateStages: list(meta?.candidate_stages),
      documentTypes: list(meta?.document_types),
      classifications: list(meta?.classifications),
      approvalTypes: Object.entries(meta?.approval_types ?? {}).map(([value, label]) => ({ value, label: String(label) })),
      roles: (meta?.roles ?? []).map((r) => ({ value: String(r.key), label: String(r.name) })),
    }
  }, [meta])
}
