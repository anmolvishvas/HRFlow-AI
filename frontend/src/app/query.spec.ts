import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession } from '@/api/client'
import { ME, TOKEN, empty, json, signInAs } from '@/features/auth/fakeApi'
import { useSessionStore } from '@/features/auth/session'

import { createAppQueryClient, installSessionCacheReset } from './query'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
})

describe('query client', () => {
  it('retries a failed query once and never a mutation', () => {
    const options = createAppQueryClient().getDefaultOptions()
    expect(options.queries?.retry).toBe(1)
    expect(options.mutations?.retry).toBe(false)
  })

  it("drops cached data when the session ends, so the next user can't see it", async () => {
    await signInAs(ME, fetchMock)
    const queryClient = createAppQueryClient()
    installSessionCacheReset(queryClient)
    queryClient.setQueryData(['platform', 'tenants', 1], { items: [] })

    fetchMock.mockResolvedValueOnce(empty(204))
    await useSessionStore().signOut()
    await flushPromises()

    expect(queryClient.getQueryData(['platform', 'tenants', 1])).toBeUndefined()
  })

  it('fetches every query again after the user signs in to an expired session', async () => {
    await signInAs(ME, fetchMock)
    const queryClient = createAppQueryClient()
    installSessionCacheReset(queryClient)
    queryClient.setQueryData(['platform', 'tenants', 1], { items: [] })
    const session = useSessionStore()
    fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
    await session.refresh()
    await flushPromises()
    expect(queryClient.getQueryState(['platform', 'tenants', 1])?.isInvalidated).toBe(false)

    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    await session.signIn(ME.email, 'copper-meadow-signal')
    await flushPromises()

    expect(queryClient.getQueryState(['platform', 'tenants', 1])?.isInvalidated).toBe(true)
  })
})
