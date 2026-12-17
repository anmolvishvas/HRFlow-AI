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

const ACTIVE = {
  id: '00000000-0000-4000-8000-000000000001',
  name: 'Northwind Labs',
  slug: 'northwind-labs',
  status: 'active',
  active_users: 4,
  invited_users: 1,
  created_at: '2026-12-16T09:00:00Z',
  updated_at: '2026-12-16T09:00:00Z',
}
const SUSPENDED = { ...ACTIVE, status: 'suspended' }
const list = (...items: unknown[]) =>
  json(200, { items, page: 1, page_size: 25, total: items.length })

/** Answers requests by `METHOD /path` from queues; records every request. */
function serve(responses: Record<string, Response[]>): void {
  fetchMock.mockImplementation((request) => {
    const key = `${request.method} ${new URL(request.url).pathname.replace('/api/v1', '')}`
    const next = responses[key]?.shift()
    if (!next) throw new Error(`unexpected ${key}`)
    return Promise.resolve(next)
  })
}

function calls(method: string): Request[] {
  return fetchMock.mock.calls.map(([request]) => request).filter((r) => r.method === method)
}

async function open(): Promise<VueWrapper> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', name: 'home', component: TenantsPage }],
  })
  await router.push('/')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  mounted = mount(TenantsPage, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    attachTo: document.body,
  })
  await flushPromises()
  return mounted
}

function dialog(): DOMWrapper<Element> {
  const element = document.querySelector('[role="dialog"]')
  if (!element) throw new Error('no dialog open')
  return new DOMWrapper(element)
}

function button(within: VueWrapper | DOMWrapper<Element>, text: string) {
  const found = within.findAll('button').find((candidate) => candidate.text() === text)
  if (!found) throw new Error(`no button "${text}"`)
  return found
}

async function fillCreate(values: [string, string, string]): Promise<void> {
  await button(mounted as VueWrapper, 'Create tenant').trigger('click')
  await flushPromises()
  const inputs = dialog().findAll('input')
  for (const [index, value] of values.entries()) {
    await inputs[index]?.setValue(value)
  }
  await dialog().get('form').trigger('submit')
  await flushPromises()
  await vi.waitFor(() => {
    expect(document.querySelector('[role="dialog"] button[aria-busy]')).toBeNull()
  })
  await flushPromises()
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

describe('creating a tenant', () => {
  it('posts the form, closes the dialog, confirms and reloads the list', async () => {
    serve({
      'GET /platform/tenants': [list(), list(ACTIVE)],
      'POST /platform/tenants': [json(201, ACTIVE)],
    })
    const wrapper = await open()
    await fillCreate([' Northwind Labs ', 'northwind-labs', 'people.lead@example.test'])

    expect(await calls('POST')[0]?.json()).toEqual({
      name: 'Northwind Labs',
      slug: 'northwind-labs',
      admin_email: 'people.lead@example.test',
    })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(wrapper.get('[role="status"]').text()).toBe(
      'Northwind Labs was created. An invite was sent to people.lead@example.test.',
    )
    expect(wrapper.text()).toContain('northwind-labs')
  })

  it('goes back to the first page, where the new tenant is listed', async () => {
    const firstPage = Array.from({ length: 25 }, (_, index) => ({
      ...ACTIVE,
      id: `00000000-0000-4000-8000-${String(index + 10).padStart(12, '0')}`,
      slug: `synthetic-${String(index)}`,
    }))
    const page = (items: unknown[], number: number) =>
      json(200, { items, page: number, page_size: 25, total: 26 })
    serve({
      'GET /platform/tenants': [page(firstPage, 1), page([ACTIVE], 2), page(firstPage, 1)],
      'POST /platform/tenants': [json(201, ACTIVE)],
    })
    const wrapper = await open()
    await button(wrapper, 'Next').trigger('click')
    await flushPromises()
    await fillCreate(['Northwind Labs', 'northwind-labs', 'people.lead@example.test'])

    const pages = calls('GET').map((request) => new URL(request.url).searchParams.get('page'))
    expect(pages.at(-1)).toBe('1')
    expect(wrapper.text()).toContain('Showing 1–25 of 26')
  })

  it('checks the fields before calling the API', async () => {
    serve({ 'GET /platform/tenants': [list()] })
    await open()
    await fillCreate(['N', 'Not A Slug', 'nobody'])

    const text = dialog().text()
    expect(text).toContain('Use at least 2 characters.')
    expect(text).toContain('Use 3–40 lowercase letters, digits or hyphens.')
    expect(text).toContain('Enter a valid email address')
    expect(calls('POST')).toHaveLength(0)
  })

  it('keeps the dialog open with the server reason when the slug is taken', async () => {
    serve({
      'GET /platform/tenants': [list(ACTIVE)],
      'POST /platform/tenants': [
        json(409, {
          type: 'https://hrflow.app/problems/conflict',
          title: 'Conflict',
          status: 409,
          detail: 'This slug is already used by another tenant.',
        }),
      ],
    })
    await open()
    await fillCreate(['Northwind Again', 'northwind-labs', 'second.admin@example.test'])

    expect(dialog().get('[role="alert"]').text()).toBe(
      'This slug is already used by another tenant.',
    )
    expect(calls('GET')).toHaveLength(1)
  })

  it('shows server field errors on their fields', async () => {
    serve({
      'GET /platform/tenants': [list()],
      'POST /platform/tenants': [
        problem(422, 'validation', [
          { field: 'admin_email', code: 'invalid', message: 'Enter a valid email address.' },
        ]),
      ],
    })
    await open()
    await fillCreate(['Northwind Labs', 'northwind-labs', 'people.lead@example.test'])

    const emailInput = dialog().findAll('input')[2]
    expect(emailInput?.attributes('aria-invalid')).toBe('true')
    expect(dialog().text()).toContain('Enter a valid email address.')
    expect(dialog().get('[role="alert"]').text()).toContain('Check the highlighted fields.')

    // It stays when focus leaves the field, and goes once the user changes it.
    await emailInput?.trigger('blur')
    await flushPromises()
    expect(emailInput?.attributes('aria-invalid')).toBe('true')
    await emailInput?.setValue('people.lead2@example.test')
    await flushPromises()
    expect(emailInput?.attributes('aria-invalid')).toBeUndefined()
  })

  it('offers creation from the empty state', async () => {
    serve({ 'GET /platform/tenants': [list()] })
    const wrapper = await open()
    const buttons = wrapper.findAll('button').filter((b) => b.text() === 'Create tenant')
    await buttons.at(-1)?.trigger('click')
    await flushPromises()
    expect(dialog().text()).toContain('Create tenant')
  })
})

describe('suspending and reactivating', () => {
  it('confirms by name, suspends, and reloads the list', async () => {
    serve({
      'GET /platform/tenants': [list(ACTIVE), list(SUSPENDED)],
      'PATCH /platform/tenants/00000000-0000-4000-8000-000000000001': [json(200, SUSPENDED)],
    })
    const wrapper = await open()
    await button(wrapper, 'Suspend').trigger('click')
    await flushPromises()

    expect(dialog().text()).toContain('Suspend Northwind Labs?')
    expect(dialog().text()).toContain('signed out at once')
    const confirm = button(dialog(), 'Suspend tenant')
    expect(confirm.classes()).toContain('bg-danger')
    await confirm.trigger('click')
    await flushPromises()

    expect(await calls('PATCH')[0]?.json()).toEqual({ status: 'suspended' })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(wrapper.get('[role="status"]').text()).toBe(
      'Northwind Labs was suspended. Its users were signed out.',
    )
    expect(wrapper.text()).toContain('Reactivate')
  })

  it('reactivates a suspended tenant', async () => {
    serve({
      'GET /platform/tenants': [list(SUSPENDED), list(ACTIVE)],
      'PATCH /platform/tenants/00000000-0000-4000-8000-000000000001': [json(200, ACTIVE)],
    })
    const wrapper = await open()
    await button(wrapper, 'Reactivate').trigger('click')
    await flushPromises()
    await button(dialog(), 'Reactivate tenant').trigger('click')
    await flushPromises()

    expect(await calls('PATCH')[0]?.json()).toEqual({ status: 'active' })
    expect(wrapper.get('[role="status"]').text()).toBe('Northwind Labs was reactivated.')
  })

  it('changes nothing when cancelled', async () => {
    serve({ 'GET /platform/tenants': [list(ACTIVE)] })
    const wrapper = await open()
    await button(wrapper, 'Suspend').trigger('click')
    await flushPromises()
    await button(dialog(), 'Cancel').trigger('click')
    await flushPromises()

    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(calls('PATCH')).toHaveLength(0)
  })

  it('keeps the dialog open and shows the request ID when the change fails', async () => {
    serve({
      'GET /platform/tenants': [list(ACTIVE)],
      'PATCH /platform/tenants/00000000-0000-4000-8000-000000000001': [problem(500, 'internal')],
    })
    const wrapper = await open()
    await button(wrapper, 'Suspend').trigger('click')
    await flushPromises()
    await button(dialog(), 'Suspend tenant').trigger('click')
    await flushPromises()

    expect(dialog().get('[role="alert"]').text()).toContain('req-42')
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })
})
