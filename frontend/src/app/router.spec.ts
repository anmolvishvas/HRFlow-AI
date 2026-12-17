import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { bindSession } from '@/api/client'
import { ME, TOKEN, json } from '@/features/auth/fakeApi'

import { installSessionGuard, routes } from './router'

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
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const router = guardedRouter()
    await router.push('/')
    expect(router.currentRoute.value.name).toBe('home')
  })

  it('sends a signed-in user away from the sign-in page', async () => {
    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    const router = guardedRouter()
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('home')
  })
})
