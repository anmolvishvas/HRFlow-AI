import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession } from '@/api/client'
import { ME, SUPER_ADMIN, signInAs } from '@/features/auth/fakeApi'

import { usePermission } from './usePermission'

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

describe('usePermission', () => {
  it('allows a permission the user holds in any scope', async () => {
    await signInAs(SUPER_ADMIN, fetchMock)
    expect(usePermission().can('platform.tenant.manage')).toBe(true)
  })

  it('refuses a permission the user does not hold', async () => {
    await signInAs(ME, fetchMock)
    expect(usePermission().can('platform.tenant.manage')).toBe(false)
  })

  it('refuses a permission listed with no scopes', async () => {
    await signInAs({ ...ME, permissions: { 'auth.user.read': [] } }, fetchMock)
    expect(usePermission().can('auth.user.read')).toBe(false)
  })

  it('refuses everything when signed out', () => {
    expect(usePermission().can('platform.tenant.manage')).toBe(false)
  })
})
