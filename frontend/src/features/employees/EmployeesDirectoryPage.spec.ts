import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { bindSession } from '@/api/client'
import { ME, json, problem, signInAs } from '@/features/auth/fakeApi'

import EmployeesDirectoryPage from './EmployeesDirectoryPage.vue'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null

function uuid(index: number): string {
  return `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`
}

const ENGINEERING = uuid(101)
const FINANCE = uuid(102)
const PUNE = uuid(201)
const ENGINEER = uuid(301)

const STRUCTURE: Record<string, unknown[]> = {
  '/api/v1/departments': [
    { id: FINANCE, name: 'Finance' },
    { id: ENGINEERING, name: 'Engineering' },
  ],
  '/api/v1/designations': [{ id: ENGINEER, title: 'Software Engineer' }],
  '/api/v1/locations': [{ id: PUNE, name: 'Pune office' }],
}

function employee(index: number, overrides: Record<string, unknown> = {}) {
  return {
    view: 'directory',
    id: uuid(index),
    employee_code: `EMP-${String(index).padStart(4, '0')}`,
    first_name: `Synthetic${String(index)}`,
    last_name: 'Person',
    work_email: `person${String(index)}@example.test`,
    department_id: ENGINEERING,
    designation_id: ENGINEER,
    location_id: PUNE,
    manager_id: null,
    manager_name: null,
    employment_type: 'full_time',
    status: 'active',
    ...overrides,
  }
}

function pageOf(items: unknown[], total: number, page = 1) {
  return { items, page, page_size: 25, total }
}

/** Answers the structure lists; directory calls get the next queued response. */
function serve(...directory: (Response | Promise<Response>)[]): void {
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname
    const items = STRUCTURE[path]
    if (items) return json(200, { items, page: 1, page_size: 100, total: items.length })
    const next = directory.shift()
    if (!next) throw new Error(`unexpected request ${request.url}`)
    return next
  })
}

function directoryQueries(): string[] {
  return fetchMock.mock.calls
    .map(([request]) => new URL(request.url))
    .filter((url) => url.pathname === '/api/v1/employees')
    .map((url) => url.search)
}

async function open(): Promise<VueWrapper> {
  // No retry here, so the failure states show at once.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/employees', name: 'employees', component: EmployeesDirectoryPage },
      { path: '/employees/:id', name: 'employee-profile', component: { template: '<p />' } },
    ],
  })
  await router.push('/employees')
  mounted = mount(EmployeesDirectoryPage, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    attachTo: document.body,
  })
  await flushPromises()
  return mounted
}

function rows(wrapper: VueWrapper): string[][] {
  return wrapper.findAll('tbody tr').map((row) => row.findAll('td').map((cell) => cell.text()))
}

function optionLabels(wrapper: VueWrapper, label: string): string[] {
  const select = wrapper
    .findAll('select')
    .find((candidate) => candidate.element.labels[0]?.textContent === label)
  if (!select) throw new Error(`no select "${label}"`)
  return select.findAll('option').map((option) => option.text())
}

function button(wrapper: VueWrapper, text: string) {
  const found = wrapper.findAll('button').find((candidate) => candidate.text() === text)
  if (!found) throw new Error(`no button "${text}"`)
  return found
}

beforeEach(async () => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
  await signInAs({ ...ME, permissions: { 'employees.directory.read': ['org'] } }, fetchMock)
  fetchMock.mockReset()
})

afterEach(() => {
  mounted?.unmount()
  mounted = null
  bindSession(null)
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('EmployeesDirectoryPage', () => {
  it('lists directory rows with structure and manager names, 25 to a page', async () => {
    serve(
      json(
        200,
        pageOf(
          [
            employee(1, { manager_id: uuid(2), manager_name: 'Synthetic2 Person' }),
            employee(2, { status: 'notice', last_name: null, department_id: uuid(999) }),
          ],
          2,
        ),
      ),
    )
    const wrapper = await open()

    expect(directoryQueries()).toEqual(['?page=1&page_size=25'])
    expect(rows(wrapper)).toEqual([
      [
        'Synthetic1 Person',
        'EMP-0001',
        'Software Engineer',
        'Engineering',
        'Synthetic2 Person',
        'Active',
      ],
      ['Synthetic2', 'EMP-0002', 'Software Engineer', '—', '—', 'On notice'],
    ])
    expect(wrapper.text()).toContain('Showing 1–2 of 2')
    expect(wrapper.get('tbody a').attributes('href')).toBe(`/employees/${uuid(1)}`)
    expect(optionLabels(wrapper, 'Department')).toEqual([
      'All departments',
      'Engineering',
      'Finance',
    ])
  })

  it('shows skeleton rows while the first page loads', async () => {
    serve(new Promise<Response>(() => undefined))
    const wrapper = await open()

    expect(wrapper.find('[role="status"]').text()).toBe('Loading employees…')
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
  })

  it('offers only active and notice to roles without inactive access', async () => {
    serve(json(200, pageOf([employee(1)], 1)))
    const wrapper = await open()

    expect(optionLabels(wrapper, 'Status')).toEqual(['All statuses', 'Active', 'On notice'])
  })

  it('offers every status to roles that can see inactive employees', async () => {
    await signInAs(
      {
        ...ME,
        permissions: {
          'employees.directory.read': ['org'],
          'employees.directory.read_inactive': ['org'],
        },
      },
      fetchMock,
    )
    serve(json(200, pageOf([employee(1)], 1)))
    const wrapper = await open()

    expect(optionLabels(wrapper, 'Status')).toEqual([
      'All statuses',
      'Onboarding',
      'Active',
      'On notice',
      'Exited',
    ])
  })

  it('searches after a pause, once two characters are typed', async () => {
    serve(json(200, pageOf([employee(1)], 1)), json(200, pageOf([employee(1)], 1)))
    const wrapper = await open()

    await wrapper.get('input').setValue('s')
    await new Promise((resolve) => setTimeout(resolve, 400))
    await flushPromises()
    expect(directoryQueries()).toEqual(['?page=1&page_size=25'])

    await wrapper.get('input').setValue('sy')
    await vi.waitFor(() => {
      expect(directoryQueries()).toHaveLength(2)
    })
    expect(directoryQueries()[1]).toBe('?q=sy&page=1&page_size=25')
  })

  it('filters on the server from the first page, and clears the filters', async () => {
    const many = Array.from({ length: 25 }, (_, index) => employee(index + 1))
    serve(
      json(200, pageOf(many, 30)),
      json(200, pageOf([employee(26)], 30, 2)),
      json(200, pageOf([], 0)),
      json(200, pageOf(many, 30)),
    )
    const wrapper = await open()
    await button(wrapper, 'Next').trigger('click')
    await flushPromises()

    await wrapper.findAll('select')[0]?.setValue(FINANCE)
    await flushPromises()
    expect(directoryQueries()).toEqual([
      '?page=1&page_size=25',
      '?page=2&page_size=25',
      `?department_id=${FINANCE}&page=1&page_size=25`,
    ])
    expect(wrapper.text()).toContain('No results match these filters')

    await button(wrapper, 'Clear filters').trigger('click')
    await flushPromises()
    expect(directoryQueries()).toHaveLength(4)
    expect(rows(wrapper)).toHaveLength(25)
  })

  it('says when the organisation has no employees yet', async () => {
    serve(json(200, pageOf([], 0)))
    const wrapper = await open()

    expect(wrapper.text()).toContain('No employees yet')
    expect(wrapper.find('table').exists()).toBe(false)
  })

  it('shows the request ID and retries after a failure', async () => {
    serve(problem(500, 'internal'), json(200, pageOf([employee(1)], 1)))
    const wrapper = await open()

    expect(wrapper.get('[role="alert"]').text()).toContain('req-42')
    await button(wrapper, 'Retry').trigger('click')
    await flushPromises()
    expect(rows(wrapper)).toHaveLength(1)
  })
})
