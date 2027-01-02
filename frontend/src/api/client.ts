import type { TokenResponse } from './types.ts'

export class ApiError extends Error {
  readonly status: number
  /** A word for the kind of failure, where the API gives one. */
  readonly code: string | null

  constructor(status: number, message: string, code: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

// The access token lives only in memory, so a script injected into the page cannot read it
// from storage. After a reload it is restored from the httpOnly refresh cookie.
let accessToken: string | null = null
let activeOrganisationId: number | null = null
let activeCompanyId: number | null = null
let refreshInFlight: Promise<TokenResponse | null> | null = null
const signedOutListeners = new Set<() => void>()

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function setActiveOrganisationId(id: number | null): void {
  activeOrganisationId = id
}

/** The company of the active organisation that requests work in. */
export function setActiveCompanyId(id: number | null): void {
  activeCompanyId = id
}

/** Called when the session can no longer be refreshed. Returns an unsubscribe function. */
export function onSignedOut(listener: () => void): () => void {
  signedOutListeners.add(listener)
  return () => signedOutListeners.delete(listener)
}

async function errorFrom(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null)
  let message = response.statusText || `Request failed (${response.status})`
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail = body.detail
    if (typeof detail === 'string') {
      message = detail
    } else if (Array.isArray(detail) && detail.length > 0) {
      // Validation errors: show the first message.
      const first: unknown = detail[0]
      if (typeof first === 'object' && first !== null && 'msg' in first) {
        message = String(first.msg)
      }
    }
  }
  const code =
    typeof body === 'object' && body !== null && 'code' in body && typeof body.code === 'string'
      ? body.code
      : null
  return new ApiError(response.status, message, code)
}

/**
 * Exchanges the refresh cookie for a new access token. Concurrent callers share one
 * request, because each refresh token can be used only once.
 */
export function refreshSession(): Promise<TokenResponse | null> {
  refreshInFlight ??= (async () => {
    try {
      const response = await fetch('/api/v1/auth/refresh', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      })
      if (!response.ok) {
        accessToken = null
        return null
      }
      const tokens = (await response.json()) as TokenResponse
      accessToken = tokens.access_token
      return tokens
    } catch {
      return null
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

interface ApiOptions {
  method?: string
  body?: unknown
  /** Set to false for the sign-in endpoints, which need no access token. */
  auth?: boolean
  /** Extra request headers, such as Idempotency-Key. */
  headers?: Record<string, string>
  /** "blob" for a file, such as a PDF. The default reads the response as JSON. */
  responseType?: 'json' | 'blob'
}

/** Calls the LedgerNest API under /api/v1 and returns the parsed JSON body. */
export async function apiFetch<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { method = 'GET', body, auth = true, headers: extraHeaders, responseType } = options

  const send = () => {
    const headers: Record<string, string> = { Accept: 'application/json', ...extraHeaders }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`
    if (auth && activeOrganisationId !== null) {
      headers['X-Organisation-Id'] = String(activeOrganisationId)
      if (activeCompanyId !== null) headers['X-Company-Id'] = String(activeCompanyId)
    }
    return fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  }

  let response = await send()
  if (response.status === 401 && auth) {
    // The access token has probably expired: refresh once and retry.
    if (await refreshSession()) {
      response = await send()
    } else {
      signedOutListeners.forEach((listener) => listener())
    }
  }

  if (!response.ok) throw await errorFrom(response)
  if (response.status === 204) return undefined as T
  if (responseType === 'blob') return (await response.blob()) as T
  return (await response.json()) as T
}

/** Fetches a file from the API, such as an invoice PDF, and saves it. */
export async function apiDownload(path: string, filename: string): Promise<void> {
  const blob = await apiFetch<Blob>(path, { responseType: 'blob' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
}
