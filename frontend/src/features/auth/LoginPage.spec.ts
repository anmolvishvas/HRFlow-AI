import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { bindSession } from '@/api/client'

import LoginPage from './LoginPage.vue'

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
    headers: { 'Content-Type': 'application/problem+json' },
  })
}

function problem(status: number, type: string): Response {
  return json(status, {
    type: `https://hrflow.app/problems/${type}`,
    title: type,
    status,
    request_id: 'req-42',
  })
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let router: Router

async function mountAt(path: string) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/login', name: 'login', component: LoginPage },
      { path: '/', component: { template: '<p>home</p>' } },
      { path: '/users', component: { template: '<p>users</p>' } },
    ],
  })
  await router.push(path)
  return mount(LoginPage, { global: { plugins: [router] }, attachTo: document.body })
}

async function fillAndSubmit(wrapper: Awaited<ReturnType<typeof mountAt>>): Promise<void> {
  const [email, password] = wrapper.findAll('input')
  await email?.setValue('asha.rao@example.test')
  await password?.setValue('copper-meadow-signal')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('LoginPage', () => {
  it('asks for both fields without calling the API', async () => {
    const wrapper = await mountAt('/login')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.text()).toContain('Enter your email address.')
    expect(wrapper.text()).toContain('Enter your password.')
    expect(document.activeElement?.getAttribute('role')).toBe('alert')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows one generic message for wrong credentials', async () => {
    fetchMock.mockResolvedValueOnce(problem(401, 'unauthenticated'))
    const wrapper = await mountAt('/login')
    await fillAndSubmit(wrapper)

    expect(wrapper.get('[role="alert"]').text()).toBe('Email or password is incorrect.')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('explains a lockout', async () => {
    fetchMock.mockResolvedValueOnce(problem(429, 'rate-limited'))
    const wrapper = await mountAt('/login')
    await fillAndSubmit(wrapper)
    expect(wrapper.get('[role="alert"]').text()).toContain('Too many sign-in attempts')
  })

  it('shows the request ID for an unexpected error', async () => {
    fetchMock.mockResolvedValueOnce(problem(500, 'internal'))
    const wrapper = await mountAt('/login')
    await fillAndSubmit(wrapper)
    expect(wrapper.get('[role="alert"]').text()).toContain('Request ID: req-42')
  })

  it('returns to the requested page after sign-in', async () => {
    fetchMock
      .mockResolvedValueOnce(
        json(200, { access_token: 'tok', token_type: 'bearer', expires_in: 900 }),
      )
      .mockResolvedValueOnce(json(200, ME))
    const wrapper = await mountAt('/login?redirect=/users')
    await fillAndSubmit(wrapper)
    expect(router.currentRoute.value.path).toBe('/users')
  })

  it('ignores a redirect to another site', async () => {
    fetchMock
      .mockResolvedValueOnce(
        json(200, { access_token: 'tok', token_type: 'bearer', expires_in: 900 }),
      )
      .mockResolvedValueOnce(json(200, ME))
    const wrapper = await mountAt('/login?redirect=//evil.example')
    await fillAndSubmit(wrapper)
    expect(router.currentRoute.value.path).toBe('/')
  })
})
