import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, bindSession, sessionFetch, toApiError, unwrap } from './client'

const PROBLEM = {
  type: 'https://hrflow.app/problems/validation',
  title: 'Validation failed',
  status: 422,
  request_id: 'req-1',
  errors: [{ field: 'email', code: 'invalid', message: 'Enter a valid email address.' }],
}

function respond(status: number): Response {
  return new Response(null, { status })
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
})

describe('sessionFetch', () => {
  it('sends the in-memory access token', async () => {
    bindSession({ accessToken: () => 'token-a', refresh: vi.fn() })
    fetchMock.mockResolvedValue(respond(200))
    await sessionFetch(new Request('http://localhost:3000/api/v1/me'))
    expect(fetchMock.mock.calls[0]?.[0].headers.get('Authorization')).toBe('Bearer token-a')
  })

  it('refreshes once and retries with the new token after a 401', async () => {
    let token = 'expired'
    const refresh = vi.fn(() => {
      token = 'fresh'
      return Promise.resolve(true)
    })
    bindSession({ accessToken: () => token, refresh })
    fetchMock.mockResolvedValueOnce(respond(401)).mockResolvedValueOnce(respond(200))

    const response = await sessionFetch(
      new Request('http://localhost:3000/api/v1/users', { method: 'POST', body: '{"a":1}' }),
    )

    expect(response.status).toBe(200)
    expect(refresh).toHaveBeenCalledTimes(1)
    const retried = fetchMock.mock.calls[1]?.[0]
    expect(retried?.headers.get('Authorization')).toBe('Bearer fresh')
    expect(await retried?.text()).toBe('{"a":1}')
  })

  it('returns the 401 when the session cannot be refreshed', async () => {
    bindSession({ accessToken: () => 'expired', refresh: () => Promise.resolve(false) })
    fetchMock.mockResolvedValue(respond(401))
    const response = await sessionFetch(new Request('http://localhost:3000/api/v1/me'))
    expect(response.status).toBe(401)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('never retries an /auth/ call', async () => {
    const refresh = vi.fn(() => Promise.resolve(true))
    bindSession({ accessToken: () => null, refresh })
    fetchMock.mockResolvedValue(respond(401))
    await sessionFetch(new Request('http://localhost:3000/api/v1/auth/login', { method: 'POST' }))
    expect(refresh).not.toHaveBeenCalled()
  })
})

describe('ApiError', () => {
  it('reads the problem type, request ID and field errors', () => {
    const error = toApiError(respond(422), PROBLEM)
    expect(error.code).toBe('validation')
    expect(error.requestId).toBe('req-1')
    expect(error.fieldErrors()).toEqual({ email: 'Enter a valid email address.' })
  })

  it('keeps the status when the body is not problem+json', () => {
    const error = toApiError(respond(502), 'Bad gateway')
    expect(error.status).toBe(502)
    expect(error.problem).toBeNull()
    expect(error.code).toBeNull()
  })

  it('is thrown by unwrap for a failed response', () => {
    expect(() => unwrap({ error: PROBLEM, response: respond(422) })).toThrow(ApiError)
    expect(unwrap({ data: { ok: true }, response: respond(200) })).toEqual({ ok: true })
  })
})
