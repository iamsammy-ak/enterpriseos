import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { vi } from 'vitest'
import type { SessionInfo } from '../api/types'
import { ToastProvider } from '../components/overlays'
import { DockProvider } from '../state/dock'
import { SessionProvider } from '../state/session'

export interface StubCall {
  method: string
  path: string
  query: URLSearchParams
  body: unknown
}

type Reply = ((call: StubCall) => unknown) | Record<string, unknown> | unknown[] | Response

export interface StubRoute {
  method?: string
  /** Exact path, or a pattern tested against the path without its query string. */
  path: string | RegExp
  reply: Reply
  status?: number
}

/** A backend error body in the shape every EnterpriseOS route uses. */
export function apiError(status: number, code: string, message: string, details?: Record<string, unknown>) {
  return new Response(JSON.stringify({ error: { code, message, details } }), { status, headers: { 'Content-Type': 'application/json' } })
}

/** A `text/event-stream` answer made of the given events. */
export function sseResponse(events: { event: string; data: unknown }[]) {
  const text = events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join('')
  const bytes = new TextEncoder().encode(text)
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      // Two chunks, cut mid-event, as a real network would deliver them.
      const cut = Math.floor(bytes.length / 2)
      controller.enqueue(bytes.slice(0, cut))
      controller.enqueue(bytes.slice(cut))
      controller.close()
    },
  })
  return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

const META = {
  departments: [
    { id: 'dep_sales', name: 'Sales' },
    { id: 'dep_engineering', name: 'Engineering' },
  ],
  periods: [{ key: 'this_month', label: 'this month' }],
  invoice_statuses: ['draft', 'sent', 'paid', 'overdue'],
  expense_statuses: ['submitted', 'approved', 'rejected'],
  expense_categories: ['travel', 'software'],
  revenue_categories: ['subscriptions'],
  leave_types: ['annual', 'sick'],
  po_statuses: ['draft', 'pending_approval', 'approved', 'issued'],
  requisition_statuses: ['draft', 'pending_approval', 'approved'],
  task_statuses: ['todo', 'in_progress', 'done'],
  deal_stages: ['lead', 'qualified', 'proposal', 'negotiation', 'won', 'lost'],
  candidate_stages: ['applied', 'interview'],
  document_types: ['invoice', 'contract'],
  classifications: ['public', 'internal', 'confidential'],
  approval_types: { purchase_order: 'Purchase order', leave: 'Leave request' },
  roles: [
    { key: 'administrator', name: 'Administrator' },
    { key: 'employee', name: 'Employee' },
    { key: 'finance_manager', name: 'Finance Manager' },
  ],
}

const DEFAULTS: StubRoute[] = [
  { path: '/api/meta', reply: META },
  { path: '/api/health', reply: { status: 'ok', version: '0.1.0', engine: 'deterministic', engine_label: 'Deterministic engine: no language model connected' } },
  { path: '/api/notifications', reply: { items: [], unread: 0 } },
]

/**
 * Replaces `fetch` with a table of routes. The first matching route answers; routes given by the test win over
 * the defaults. A request nothing matches answers 404 so that a page asking for something unexpected fails loudly.
 */
export function stubFetch(routes: StubRoute[]) {
  const calls: StubCall[] = []
  const table = [...routes, ...DEFAULTS]
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const method = (init?.method ?? 'GET').toUpperCase()
    let body: unknown = undefined
    if (typeof init?.body === 'string') {
      try {
        body = JSON.parse(init.body)
      } catch {
        body = init.body
      }
    } else if (init?.body) {
      body = init.body
    }
    const call: StubCall = { method, path: url.pathname, query: url.searchParams, body }
    calls.push(call)
    const route = table.find((r) => (r.method ?? 'GET').toUpperCase() === method && (typeof r.path === 'string' ? r.path === url.pathname : r.path.test(url.pathname)))
    if (!route) return apiError(404, 'not_found', `No stub for ${method} ${url.pathname}`)
    const value = typeof route.reply === 'function' ? (route.reply as (call: StubCall) => unknown)(call) : route.reply
    if (value instanceof Response) return value
    return new Response(JSON.stringify(value), { status: route.status ?? 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', mock)
  return {
    calls,
    /** Calls to one route, in order. */
    of: (method: string, path: string | RegExp) => calls.filter((c) => c.method === method && (typeof path === 'string' ? c.path === path : path.test(c.path))),
  }
}

export function session(overrides: { permissions?: string[]; user?: Record<string, unknown>; company?: Record<string, unknown> } = {}): SessionInfo {
  return {
    user: { id: 'usr_test', name: 'Test User', email: 'test@novatech.example', role: 'finance_manager', role_name: 'Finance Manager', employee_id: 'emp_test', department: 'Finance', department_id: 'dep_finance', title: 'Tester', ...overrides.user },
    company: { id: 'novatech', name: 'NovaTech Solutions', is_demo: true, legal_name: 'NovaTech Solutions S.p.A.', currency: 'EUR', ...overrides.company },
    companies: [{ id: 'novatech', name: 'NovaTech Solutions', is_demo: true }],
    permissions: overrides.permissions ?? [],
    today: '2026-12-10',
    reference_date: '2026-12-10',
  } as unknown as SessionInfo
}

function LocationProbe() {
  const location = useLocation()
  return <span data-testid="location" data-path={location.pathname} data-search={location.search} hidden />
}

/** Renders a page inside everything the real app wraps it in, at the given address. */
export function renderPage(element: ReactElement, options: { route: string; path: string; permissions?: string[]; user?: Record<string, unknown>; company?: Record<string, unknown> }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0, gcTime: 0 }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[options.route]}>
        <ToastProvider>
          <SessionProvider session={session(options)}>
            <DockProvider>
              <Routes>
                <Route path={options.path} element={element} />
                <Route path="*" element={<span data-testid="elsewhere" />} />
              </Routes>
              <LocationProbe />
            </DockProvider>
          </SessionProvider>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

export function page<T>(items: T[], extra: Record<string, unknown> = {}) {
  return { items, total: items.length, page: 1, page_size: 25, ...extra }
}
