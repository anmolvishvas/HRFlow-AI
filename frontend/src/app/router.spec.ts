import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { bindSession } from '@/api/client'

import { installSessionGuard, routes } from './router'

const ME = {
  id: '00000000-0000-4000-8000-000000000001',
  email: 'asha.rao@example.test',
  status: 'active',
  organisation: { id: '00000000-0000-4000-8000-0000000000aa', name: 'Northwind Labs' },
  roles: ['employee'],
  permissions: {},
  employee_id: null,
  privacy_notice: null,
  password_change_required: false,
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

function guardedRouter(): Router {
  const router = createRouter({ history: createMemoryHistory(), routes })
  installSessionGuard(router)
  return router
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

describe('session guard', () => {
  it('sends a signed-out user to sign-in, remembering the page', async () => {
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    const router = guardedRouter()
    await router.push('/some/page')
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.redirect).toBe('/some/page')
  })

  it('lets a restored session into the app', async () => {
    fetchMock
      .mockResolvedValueOnce(
        json(200, { access_token: 'tok', token_type: 'bearer', expires_in: 900 }),
      )
      .mockResolvedValueOnce(json(200, ME))
    const router = guardedRouter()
    await router.push('/')
    expect(router.currentRoute.value.name).toBe('home')
  })

  it('sends a signed-in user away from the sign-in page', async () => {
    fetchMock
      .mockResolvedValueOnce(
        json(200, { access_token: 'tok', token_type: 'bearer', expires_in: 900 }),
      )
      .mockResolvedValueOnce(json(200, ME))
    const router = guardedRouter()
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('home')
  })
})
