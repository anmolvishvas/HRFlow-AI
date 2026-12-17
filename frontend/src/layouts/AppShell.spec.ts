import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RouterView, createMemoryHistory, createRouter } from 'vue-router'

import { bindSession } from '@/api/client'
import { createAppQueryClient } from '@/app/query'
import { routes } from '@/app/router'
import { ME, SUPER_ADMIN, empty, json, problem } from '@/features/auth/fakeApi'
import { useSessionStore } from '@/features/auth/session'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null
const NO_TENANTS = { items: [], page: 1, page_size: 25, total: 0 }
/** Responses by `METHOD /path`; anything else (Home's health check) gets a 503. */
let routesByPath: Record<string, () => Response> = {}

function respond(responses: Record<string, () => Response>): void {
  routesByPath = responses
  fetchMock.mockImplementation((request) => {
    const key = `${request.method} ${new URL(request.url).pathname.replace('/api/v1', '')}`
    return Promise.resolve(routesByPath[key]?.() ?? empty(503))
  })
}

function requested(key: string): boolean {
  return fetchMock.mock.calls.some(
    ([request]) =>
      `${request.method} ${new URL(request.url).pathname.replace('/api/v1', '')}` === key,
  )
}

async function openAs(me: unknown, path: string, responses: Record<string, () => Response> = {}) {
  respond({ 'GET /me': () => json(200, me), ...responses })
  await useSessionStore().loadMe()
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  const wrapper = mount(RouterView, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient: createAppQueryClient() }]] },
    attachTo: document.body,
  })
  mounted = wrapper
  await flushPromises()
  return wrapper
}

async function openMenu(wrapper: VueWrapper) {
  await wrapper.get('header button').trigger('keydown', { key: 'Enter' })
  await flushPromises()
}

function menuItem(text: string): HTMLElement {
  const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
    (element) => element.textContent.trim() === text,
  )
  if (!item) throw new Error(`no menu item "${text}"`)
  return item
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  mounted?.unmount()
  mounted = null
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('AppShell', () => {
  it('shows a Super Admin the platform section and the tenants page', async () => {
    const wrapper = await openAs(SUPER_ADMIN, '/platform/tenants', {
      'GET /platform/tenants': () => json(200, NO_TENANTS),
    })

    const nav = wrapper.get('nav')
    expect(nav.text()).toContain('Platform')
    expect(nav.get('a[href="/platform/tenants"]').classes()).toContain('bg-brand-soft')
    expect(wrapper.get('h1').text()).toBe('Tenants')
  })

  it('shows the 403 state at the same address and asks nothing of the API', async () => {
    const wrapper = await openAs(ME, '/platform/tenants')

    expect(wrapper.get('h1').text()).toBe("You don't have access to this page.")
    expect(wrapper.get('nav').text()).not.toContain('Tenants')
    expect(requested('GET /platform/tenants')).toBe(false)
  })

  it('names the user and their roles in the user menu', async () => {
    const wrapper = await openAs({ ...ME, roles: ['hr_manager', 'employee'] }, '/')
    expect(wrapper.get('header').text()).toContain('asha.rao@example.test')
    expect(wrapper.get('header').text()).toContain('HR Manager, Employee')

    await openMenu(wrapper)
    expect(document.body.textContent).toContain('Northwind Labs')
  })

  it('opens Change password from the user menu', async () => {
    const wrapper = await openAs(ME, '/')
    await openMenu(wrapper)
    menuItem('Change password').click()
    await vi.waitFor(() => {
      expect(wrapper.vm.$route.name).toBe('change-password')
    })
  })

  it('signs out from the user menu', async () => {
    const wrapper = await openAs(ME, '/', { 'POST /auth/logout': () => empty(204) })
    await openMenu(wrapper)
    menuItem('Sign out').click()
    await flushPromises()

    expect(requested('POST /auth/logout')).toBe(true)
    expect(useSessionStore().endedBy).toBe('signed-out')
  })

  it('keeps the session and says so when signing out fails', async () => {
    const wrapper = await openAs(ME, '/', { 'POST /auth/logout': () => problem(500, 'internal') })
    await openMenu(wrapper)
    menuItem('Sign out').click()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain("Couldn't sign out")
    expect(useSessionStore().signedIn).toBe(true)
  })
})
