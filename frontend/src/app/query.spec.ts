import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession } from '@/api/client'
import { ME, empty, signInAs } from '@/features/auth/fakeApi'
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
})
