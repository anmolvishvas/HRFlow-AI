import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { DOMWrapper, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { bindSession } from '@/api/client'
import { json, problem } from '@/features/auth/fakeApi'

import TenantsPage from './TenantsPage.vue'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null

function tenant(index: number, status = 'active') {
  return {
    id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
    name: `Synthetic Org ${String(index)}`,
    slug: `synthetic-org-${String(index)}`,
    status,
    active_users: index,
    invited_users: 1,
    created_at: '2026-12-16T23:30:00Z',
    updated_at: '2026-12-16T23:30:00Z',
  }
}

function pageOf(items: unknown[], total: number, page = 1) {
  return { items, page, page_size: 25, total }
}

async function open(): Promise<VueWrapper> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', name: 'home', component: TenantsPage }],
  })
  await router.push('/')
  // No retry here, so the failure states show at once.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  mounted = mount(TenantsPage, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    attachTo: document.body,
  })
  await flushPromises()
  return mounted
}

function button(wrapper: VueWrapper | DOMWrapper<Element>, text: string) {
  const found = wrapper.findAll('button').find((candidate) => candidate.text() === text)
  if (!found) throw new Error(`no button "${text}"`)
  return found
}

function requestedPages(): (string | null)[] {
  return fetchMock.mock.calls.map(([request]) => new URL(request.url).searchParams.get('page'))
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

describe('TenantsPage', () => {
  it('lists tenant metadata, newest first, 25 to a page', async () => {
    fetchMock.mockResolvedValueOnce(json(200, pageOf([tenant(1), tenant(2, 'suspended')], 2)))
    const wrapper = await open()

    const request = fetchMock.mock.calls[0]?.[0]
    expect(new URL(request?.url ?? '').search).toBe('?page=1&page_size=25')
    const rows = wrapper
      .findAll('tbody tr')
      .map((row) => row.findAll('td').map((cell) => cell.text()))
    expect(rows).toEqual([
      ['Synthetic Org 1', 'synthetic-org-1', 'Active', '1', '1', '16 Dec 2026', 'Suspend'],
      ['Synthetic Org 2', 'synthetic-org-2', 'Suspended', '2', '1', '16 Dec 2026', 'Reactivate'],
    ])
    expect(wrapper.text()).toContain('Showing 1–2 of 2')
  })

  it('shows skeleton rows while the first page loads', async () => {
    fetchMock.mockReturnValueOnce(new Promise(() => undefined))
    const wrapper = await open()

    expect(wrapper.get('[role="status"]').text()).toBe('Loading tenants…')
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
  })

  it('pages through the list', async () => {
    const first = Array.from({ length: 25 }, (_, index) => tenant(index + 1))
    fetchMock
      .mockResolvedValueOnce(json(200, pageOf(first, 27)))
      .mockResolvedValueOnce(json(200, pageOf([tenant(26), tenant(27)], 27, 2)))
    const wrapper = await open()
    const [previous, next] = wrapper.get('footer').findAll('button')
    expect(previous?.attributes('disabled')).toBeDefined()

    await next?.trigger('click')
    await flushPromises()

    expect(requestedPages()).toEqual(['1', '2'])
    expect(wrapper.text()).toContain('Showing 26–27 of 27')
    expect(wrapper.get('footer').findAll('button')[1]?.attributes('disabled')).toBeDefined()
  })

  it('explains an empty list', async () => {
    fetchMock.mockResolvedValueOnce(json(200, pageOf([], 0)))
    const wrapper = await open()

    expect(wrapper.text()).toContain('No tenants yet')
    expect(wrapper.find('table').exists()).toBe(false)
  })

  it('shows a load failure with its request ID and retries', async () => {
    fetchMock
      .mockResolvedValueOnce(problem(500, 'internal'))
      .mockResolvedValueOnce(json(200, pageOf([tenant(1)], 1)))
    const wrapper = await open()

    expect(wrapper.get('[role="alert"]').text()).toContain("Couldn't load tenants.")
    expect(wrapper.get('[role="alert"]').text()).toContain('req-42')
    await button(wrapper, 'Retry').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Synthetic Org 1')
  })
})
