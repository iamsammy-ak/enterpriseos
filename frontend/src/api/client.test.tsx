import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ApiError, api, errorMessage, setUnauthenticatedHandler, withQuery } from './client'
import { ErrorState, QueryView } from '../components/states'
import { ErrorBanner } from '../components/Outcome'

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
  setUnauthenticatedHandler(null)
})

describe('withQuery', () => {
  it('skips empty values and encodes the rest', () => {
    expect(withQuery('/api/x', { q: 'a b&c', page: 2, open: false, none: undefined, nil: null, blank: '' })).toBe('/api/x?q=a%20b%26c&page=2&open=false')
    expect(withQuery('/api/x?a=1', { b: 2 })).toBe('/api/x?a=1&b=2')
    expect(withQuery('/api/x', {})).toBe('/api/x')
  })
})

describe('api client', () => {
  it('returns the JSON body and sends JSON with the session cookie', async () => {
    const fetchMock = vi.fn(async () => json(200, { id: 'inv_1' }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.post('/api/finance/invoices', { amount: 10 })).resolves.toEqual({ id: 'inv_1' })
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/finance/invoices')
    expect(init.credentials).toBe('same-origin')
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json')
    expect(init.body).toBe('{"amount":10}')
  })

  it('does not set a JSON content type on uploads', async () => {
    const fetchMock = vi.fn(async () => json(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    await api.upload('/api/documents', new FormData())
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
    expect((init.headers as Record<string, string>)['Content-Type']).toBeUndefined()
  })

  it('treats 204 as an empty answer', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 204 })))
    await expect(api.delete('/api/documents/doc_1')).resolves.toBeUndefined()
  })

  it('turns a 403 into a no-access error that names the permission', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(403, { error: { code: 'permission_denied', message: 'You are not allowed to see salaries.', details: { permission: 'hr.salary.read' } } })))
    const error = (await api.get('/api/hr/payroll').catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(403)
    expect(error.isNoAccess).toBe(true)
    expect(error.permission).toBe('hr.salary.read')
    expect(error.message).toBe('You are not allowed to see salaries.')
  })

  it('joins alternative permissions', () => {
    expect(new ApiError(403, 'permission_denied', 'No', { permission: ['sales.read', 'sales.manage'] }).permission).toBe('sales.read or sales.manage')
  })

  it('keeps validation and conflict messages from the backend', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(422, { error: { code: 'validation_error', message: 'Quantity must be positive.', details: { field: 'quantity' } } })))
    const invalid = (await api.post('/api/x').catch((e: unknown) => e)) as ApiError
    expect([invalid.status, invalid.code, invalid.message, invalid.isNoAccess]).toEqual([422, 'validation_error', 'Quantity must be positive.', false])
    vi.stubGlobal('fetch', vi.fn(async () => json(409, { error: { code: 'conflict', message: 'The deal is already in that stage.' } })))
    expect(errorMessage(await api.post('/api/x').catch((e: unknown) => e))).toBe('The deal is already in that stage.')
  })

  it('falls back to a generic message when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>Bad gateway</html>', { status: 502 })))
    const error = (await api.get('/api/x').catch((e: unknown) => e)) as ApiError
    expect([error.status, error.code, error.message]).toEqual([502, 'http_error', 'The server answered 502.'])
  })

  it('reports an unreachable server', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    const error = (await api.get('/api/x').catch((e: unknown) => e)) as ApiError
    expect([error.status, error.code]).toEqual([0, 'network_error'])
  })

  it('signs the user out on a 401, except for the session probe itself', async () => {
    const handler = vi.fn()
    setUnauthenticatedHandler(handler)
    vi.stubGlobal('fetch', vi.fn(async () => json(401, { error: { code: 'unauthenticated', message: 'Sign in first.' } })))
    await api.get('/api/auth/me').catch(() => undefined)
    expect(handler).not.toHaveBeenCalled()
    const error = (await api.get('/api/finance/overview').catch((e: unknown) => e)) as ApiError
    expect(error.isUnauthenticated).toBe(true)
    expect(handler).toHaveBeenCalledTimes(1)
  })
})

describe('the 403 no-access state', () => {
  const refusal = new ApiError(403, 'permission_denied', 'You are not allowed to see supplier data.', { permission: 'procurement.read' })

  it('says so plainly and names the missing permission', () => {
    render(<ErrorState error={refusal} onRetry={() => {}} />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent("You don't have access to this")
    expect(alert).toHaveTextContent('You are not allowed to see supplier data.')
    expect(alert).toHaveTextContent('Missing permission: procurement.read')
    // A refusal is not a failure the user can retry away.
    expect(screen.queryByRole('button', { name: /try again/i })).not.toBeInTheDocument()
  })

  it('is what QueryView renders for a refused query, never the data', () => {
    render(
      <QueryView query={{ data: undefined, error: refusal, isLoading: false, refetch: () => {} }}>
        {() => <span>secret figures</span>}
      </QueryView>,
    )
    expect(screen.getByText("You don't have access to this")).toBeInTheDocument()
    expect(screen.queryByText('secret figures')).not.toBeInTheDocument()
  })

  it('other failures show the message and a retry', () => {
    const retry = vi.fn()
    render(<ErrorState error={new ApiError(500, 'internal_error', 'The report could not be built.')} onRetry={retry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('This could not be loaded')
    expect(screen.getByRole('alert')).toHaveTextContent('The report could not be built.')
    screen.getByRole('button', { name: /try again/i }).click()
    expect(retry).toHaveBeenCalled()
  })

  it('a refused write names the permission in its banner', () => {
    render(<ErrorBanner error={refusal} />)
    expect(screen.getByRole('alert')).toHaveTextContent('procurement.read')
  })
})
