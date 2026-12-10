/** Thin fetch wrapper for the EnterpriseOS JSON API. Every failure becomes an ApiError with the backend's code. */

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown> | null
}

export class ApiError extends Error {
  status: number
  code: string
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details?: Record<string, unknown> | null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details ?? {}
  }

  /** The permission key the backend says is missing (403 permission_denied). */
  get permission(): string | null {
    const p = this.details.permission
    if (typeof p === 'string') return p
    if (Array.isArray(p)) return p.join(' or ')
    return null
  }

  get isNoAccess(): boolean {
    return this.status === 403 && this.code === 'permission_denied'
  }

  get isUnauthenticated(): boolean {
    return this.status === 401
  }
}

type Query = Record<string, string | number | boolean | null | undefined>

export function withQuery(path: string, query?: Query): string {
  if (!query) return path
  const parts: string[] = []
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
  }
  if (!parts.length) return path
  return path + (path.includes('?') ? '&' : '?') + parts.join('&')
}

let onUnauthenticated: (() => void) | null = null

/** Registered by the session provider: called when any request answers 401. */
export function setUnauthenticatedHandler(handler: (() => void) | null) {
  onUnauthenticated = handler
}

export async function parseError(response: Response): Promise<ApiError> {
  let code = 'http_error'
  let message = `The server answered ${response.status}.`
  let details: Record<string, unknown> | null = null
  try {
    const body = (await response.json()) as { error?: ApiErrorBody; detail?: unknown }
    if (body && body.error) {
      code = body.error.code || code
      message = body.error.message || message
      details = body.error.details ?? null
    } else if (body && typeof body.detail === 'string') {
      message = body.detail
    }
  } catch {
    /* not JSON: keep the generic message */
  }
  return new ApiError(response.status, code, message, details)
}

async function request<T>(method: string, path: string, options: { query?: Query; body?: unknown; form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: BodyInit | undefined
  if (options.form) {
    body = options.form
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }
  let response: Response
  try {
    response = await fetch(withQuery(path, options.query), {
      method,
      headers,
      body,
      credentials: 'same-origin',
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'network_error', 'The server could not be reached. Check that EnterpriseOS is running.')
  }
  if (!response.ok) {
    const error = await parseError(response)
    if (error.isUnauthenticated && onUnauthenticated && !path.startsWith('/api/auth/')) onUnauthenticated()
    throw error
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>('GET', path, { query, signal }),
  post: <T>(path: string, body?: unknown, query?: Query) => request<T>('POST', path, { body: body ?? {}, query }),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, { body: body ?? {} }),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, { body: body ?? {} }),
  delete: <T>(path: string, query?: Query) => request<T>('DELETE', path, { query }),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, { form }),
}

/** Downloads an export or report through the browser (same-origin, cookie attached). */
export function downloadUrl(path: string, query?: Query): string {
  return withQuery(path, query)
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Something went wrong.'
}
