import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiFetch, onSignedOut, setAccessToken, setActiveOrganisationId } from './client.ts'

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('apiFetch', () => {
  const fetchMock = vi.fn<typeof fetch>()

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
    setAccessToken('old-token')
    setActiveOrganisationId(7)
  })

  afterEach(() => {
    fetchMock.mockReset()
    vi.unstubAllGlobals()
  })

  it('sends the access token and the active organisation', async () => {
    fetchMock.mockResolvedValueOnce(json(200, { ok: true }))

    await apiFetch('/organisations/current')

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/organisations/current')
    expect(init?.headers).toMatchObject({
      Authorization: 'Bearer old-token',
      'X-Organisation-Id': '7',
    })
  })

  it('refreshes once and retries when the access token has expired', async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, { detail: 'Not signed in' }))
      .mockResolvedValueOnce(json(200, { access_token: 'new-token', expires_in: 900, user: {} }))
      .mockResolvedValueOnce(json(200, { name: 'Acme' }))

    await expect(apiFetch('/organisations/current')).resolves.toEqual({ name: 'Acme' })

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/v1/organisations/current',
      '/api/v1/auth/refresh',
      '/api/v1/organisations/current',
    ])
    expect(fetchMock.mock.calls[2][1]?.headers).toMatchObject({
      Authorization: 'Bearer new-token',
    })
  })

  it('uses a single refresh for requests that fail at the same time', async () => {
    let refreshCalls = 0
    let signedIn = false
    fetchMock.mockImplementation(async (url) => {
      if (url === '/api/v1/auth/refresh') {
        refreshCalls += 1
        signedIn = true
        return json(200, { access_token: 'new-token', expires_in: 900, user: {} })
      }
      return signedIn ? json(200, { ok: true }) : json(401, { detail: 'Not signed in' })
    })

    await Promise.all([apiFetch('/a'), apiFetch('/b'), apiFetch('/c')])

    expect(refreshCalls).toBe(1)
  })

  it('reports sign-out when the session cannot be refreshed', async () => {
    const signedOut = vi.fn()
    const unsubscribe = onSignedOut(signedOut)
    fetchMock
      .mockResolvedValueOnce(json(401, { detail: 'Not signed in' }))
      .mockResolvedValueOnce(json(401, { detail: 'Session expired' }))

    await expect(apiFetch('/organisations')).rejects.toBeInstanceOf(ApiError)
    expect(signedOut).toHaveBeenCalledOnce()
    unsubscribe()
  })

  it('does not try to refresh for sign-in requests', async () => {
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Incorrect email or password' }))

    await expect(
      apiFetch('/auth/login', { method: 'POST', body: {}, auth: false }),
    ).rejects.toThrow('Incorrect email or password')
    expect(fetchMock).toHaveBeenCalledOnce()
  })

  it('shows the first validation message', async () => {
    fetchMock.mockResolvedValueOnce(
      json(422, { detail: [{ msg: 'String should have at least 10 characters' }] }),
    )

    await expect(apiFetch('/auth/register', { method: 'POST', body: {}, auth: false })).rejects.toThrow(
      'String should have at least 10 characters',
    )
  })
})
