import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, bindSession } from '@/api/client'

import { ME, TOKEN, json } from './fakeApi'
import { useSessionStore } from './session'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

function calls(): string[] {
  return fetchMock.mock.calls.map(
    ([request]) => `${request.method} ${new URL(request.url).pathname}`,
  )
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
})

describe('session store', () => {
  it('signs in, keeps the token in memory and loads /me', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const session = useSessionStore()

    await session.signIn('asha.rao@example.test', 'copper-meadow-signal')

    expect(session.signedIn).toBe(true)
    expect(session.accessToken).toBe('tok')
    expect(session.user?.email).toBe('asha.rao@example.test')
    expect(fetchMock.mock.calls[1]?.[0].headers.get('Authorization')).toBe('Bearer tok')
    expect(localStorage.length).toBe(0)
  })

  it('throws an ApiError and stays signed out on a wrong password', async () => {
    fetchMock.mockResolvedValueOnce(
      json(401, { type: 'https://hrflow.app/problems/unauthenticated', title: 'x', status: 401 }),
    )
    const session = useSessionStore()
    await expect(session.signIn('a@example.test', 'wrong-password')).rejects.toBeInstanceOf(
      ApiError,
    )
    expect(session.signedIn).toBe(false)
    expect(session.accessToken).toBeNull()
  })

  it('restores a session from the refresh cookie, with the CSRF header', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const session = useSessionStore()

    await session.restore()
    await session.restore()

    expect(calls()).toEqual(['POST /api/v1/auth/refresh', 'GET /api/v1/me'])
    expect(fetchMock.mock.calls[0]?.[0].headers.get('X-Requested-With')).toBe('HRFlow')
    expect(session.signedIn).toBe(true)
  })

  it('is signed out when there is no valid refresh cookie', async () => {
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    const session = useSessionStore()
    await session.restore()
    expect(session.status).toBe('signed-out')
  })

  it('keeps the user when the session expires, and stops asking to refresh', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const session = useSessionStore()
    await session.signIn(ME.email, 'copper-meadow-signal')
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))

    expect(await session.refresh()).toBe(false)
    expect(await session.refresh()).toBe(false)

    expect(calls().filter((call) => call === 'POST /api/v1/auth/refresh')).toHaveLength(1)
    expect(session.expired).toBe(true)
    expect(session.signedIn).toBe(true)
    expect(session.user?.email).toBe(ME.email)
    expect(session.accessToken).toBeNull()
  })

  it('ends the expiry when the user signs in again', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const session = useSessionStore()
    await session.signIn(ME.email, 'copper-meadow-signal')
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    await session.refresh()

    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    await session.signIn(ME.email, 'copper-meadow-signal')

    expect(session.expired).toBe(false)
    expect(session.accessToken).toBe('tok')
  })

  it('signs out locally from an expired session', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const session = useSessionStore()
    await session.signIn(ME.email, 'copper-meadow-signal')
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    await session.refresh()

    session.leaveExpired()

    expect(session.status).toBe('signed-out')
    expect(session.endedBy).toBe('signed-out')
    expect(session.expired).toBe(false)
    expect(session.user).toBeNull()
  })

  it('shares one refresh between concurrent callers', async () => {
    fetchMock.mockResolvedValue(json(200, TOKEN))
    const session = useSessionStore()
    await Promise.all([session.refresh(), session.refresh()])
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('ends the session after the server signs out', async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, TOKEN))
      .mockResolvedValueOnce(json(200, ME))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    const session = useSessionStore()
    await session.signIn('asha.rao@example.test', 'copper-meadow-signal')

    await session.signOut()

    expect(fetchMock.mock.calls[2]?.[0].headers.get('X-Requested-With')).toBe('HRFlow')
    expect(session.status).toBe('signed-out')
    expect(session.accessToken).toBeNull()
    expect(session.user).toBeNull()
  })

  it('keeps the session when the server cannot sign out', async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, TOKEN))
      .mockResolvedValueOnce(json(200, ME))
      .mockRejectedValueOnce(new TypeError('network'))
    const session = useSessionStore()
    await session.signIn('asha.rao@example.test', 'copper-meadow-signal')

    await expect(session.signOut()).rejects.toThrow('network')

    expect(session.signedIn).toBe(true)
  })

  it('keeps the session when the server refuses to sign out', async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, TOKEN))
      .mockResolvedValueOnce(json(200, ME))
      .mockResolvedValueOnce(json(500, { type: 'x', title: 'x', status: 500 }))
    const session = useSessionStore()
    await session.signIn('asha.rao@example.test', 'copper-meadow-signal')

    await expect(session.signOut()).rejects.toBeInstanceOf(ApiError)

    expect(session.signedIn).toBe(true)
  })
})
