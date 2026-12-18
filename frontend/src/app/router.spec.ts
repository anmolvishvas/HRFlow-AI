import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { bindSession } from '@/api/client'
import {
  ME,
  ME_NOTICE_PENDING,
  SUPER_ADMIN_FIRST_LOGIN,
  TOKEN,
  empty,
  json,
} from '@/features/auth/fakeApi'
import { useSessionStore } from '@/features/auth/session'

import { installSessionEndRedirect, installSessionGuard, routes } from './router'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

function guardedRouter(): Router {
  const router = createRouter({ history: createMemoryHistory(), routes })
  installSessionGuard(router)
  installSessionEndRedirect(router)
  return router
}

function restoresAs(me: unknown): void {
  fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, me))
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

describe('account gates', () => {
  it('sends a Super Admin on the bootstrap password to change it first', async () => {
    restoresAs(SUPER_ADMIN_FIRST_LOGIN)
    const router = guardedRouter()
    await router.push('/')
    expect(router.currentRoute.value.name).toBe('change-password')

    await router.push('/privacy-notice')
    expect(router.currentRoute.value.name).toBe('change-password')
  })

  it('sends a user with a pending notice to it, remembering the page', async () => {
    restoresAs(ME_NOTICE_PENDING)
    const router = guardedRouter()
    await router.push('/some/page')
    expect(router.currentRoute.value.name).toBe('privacy-notice')
    expect(router.currentRoute.value.query.redirect).toBe('/some/page')
  })

  it('does not remember Home as the page to return to', async () => {
    restoresAs(ME_NOTICE_PENDING)
    const router = guardedRouter()
    await router.push('/')
    expect(router.currentRoute.value.name).toBe('privacy-notice')
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('still lets a user with a pending notice change their password', async () => {
    restoresAs(ME_NOTICE_PENDING)
    const router = guardedRouter()
    await router.push('/change-password')
    expect(router.currentRoute.value.name).toBe('change-password')
  })

  it('lets a user who has acknowledged the notice read it again', async () => {
    restoresAs({
      ...ME,
      privacy_notice: {
        notice_version: '2026-12-v1',
        acknowledged: true,
        acknowledged_at: '2026-12-01T09:00:00Z',
      },
    })
    const router = guardedRouter()
    await router.push('/privacy-notice')
    expect(router.currentRoute.value.name).toBe('privacy-notice')
  })

  it('sends a user without a notice away from the notice page', async () => {
    restoresAs(ME)
    const router = guardedRouter()
    await router.push('/privacy-notice')
    expect(router.currentRoute.value.name).toBe('home')
  })

  it('sends a signed-out user from the gate pages to sign-in', async () => {
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    const router = guardedRouter()
    await router.push('/change-password')
    expect(router.currentRoute.value.name).toBe('login')
  })
})

describe('session end', () => {
  async function signedInAt(path: string): Promise<Router> {
    restoresAs(ME)
    const router = guardedRouter()
    await router.push(path)
    expect(router.currentRoute.value.path).toBe(path)
    return router
  }

  it('keeps the page when the session expires, for the session-expired dialog', async () => {
    const router = await signedInAt('/some/page')
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    await useSessionStore().refresh()
    await flushPromises()
    expect(useSessionStore().expired).toBe(true)
    expect(router.currentRoute.value.path).toBe('/some/page')
  })

  it('brings the user back to the same page if signing in again cannot load them', async () => {
    const router = await signedInAt('/some/page')
    fetchMock
      .mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
      .mockResolvedValueOnce(json(200, TOKEN))
      .mockResolvedValueOnce(json(500, { type: 'x', title: 'x', status: 500 }))
    const session = useSessionStore()
    await session.refresh()
    await expect(session.signIn(ME.email, 'cedar-lantern-orbit')).rejects.toThrow()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query).toEqual({ redirect: '/some/page' })
  })

  it('confirms a password change on the sign-in page', async () => {
    const router = await signedInAt('/change-password')
    useSessionStore().endLocally()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query).toEqual({ changed: '1' })
  })

  it('goes to a plain sign-in page after signing out', async () => {
    const router = await signedInAt('/some/page')
    fetchMock.mockResolvedValueOnce(empty(204))
    await useSessionStore().signOut()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query).toEqual({})
  })
})
