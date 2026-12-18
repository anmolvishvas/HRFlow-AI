import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { bindSession } from '@/api/client'
import { json, problem } from '@/features/auth/fakeApi'

import EmployeeProfilePage from './EmployeeProfilePage.vue'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null

function uuid(index: number): string {
  return `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`
}

const EMPLOYEE = uuid(1)
const MANAGER = uuid(2)

const STRUCTURE: Record<string, unknown[]> = {
  '/api/v1/departments': [{ id: uuid(101), name: 'Engineering' }],
  '/api/v1/designations': [{ id: uuid(301), title: 'Software Engineer' }],
  '/api/v1/locations': [{ id: uuid(201), name: 'Pune office' }],
}

const DIRECTORY_VIEW = {
  view: 'directory',
  id: EMPLOYEE,
  employee_code: 'EMP-0001',
  first_name: 'Diya',
  last_name: 'Nair',
  work_email: 'diya@example.test',
  department_id: uuid(101),
  designation_id: uuid(301),
  location_id: uuid(201),
  manager_id: MANAGER,
  employment_type: 'full_time',
  status: 'notice',
}

const HR_VIEW = {
  ...DIRECTORY_VIEW,
  view: 'hr',
  phone: '+919800000210',
  date_of_joining: '2026-01-05',
  probation_end_date: null,
  exit_date: '2027-01-15',
  exit_reason: 'Relocating',
  version: 3,
  user_id: null,
  created_at: '2026-01-05T04:00:00Z',
  updated_at: '2026-12-01T04:00:00Z',
  sensitive: {
    pan_hint: '234F',
    uan_hint: null,
    esi_hint: null,
    bank_account_hint: '4821',
    recorded: ['pan', 'bank_account', 'date_of_birth'],
  },
}

const MANAGER_VIEW = { ...DIRECTORY_VIEW, id: MANAGER, first_name: 'Aarav', last_name: 'Mehta' }

/** Answers the structure lists, and each employee ID from `employees`. */
function serve(employees: Record<string, () => Response>): void {
  fetchMock.mockImplementation((request) => {
    const path = new URL(request.url).pathname
    const items = STRUCTURE[path]
    if (items) {
      return Promise.resolve(json(200, { items, page: 1, page_size: 100, total: items.length }))
    }
    const answer = employees[path.replace('/api/v1/employees/', '')]
    if (!answer) throw new Error(`unexpected request ${request.url}`)
    return Promise.resolve(answer())
  })
}

async function open(): Promise<VueWrapper> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/employees', name: 'employees', component: { template: '<p />' } },
      { path: '/employees/:id', name: 'employee-profile', component: EmployeeProfilePage },
    ],
  })
  await router.push(`/employees/${EMPLOYEE}`)
  mounted = mount(EmployeeProfilePage, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    attachTo: document.body,
  })
  await flushPromises()
  return mounted
}

function definitions(wrapper: VueWrapper, heading: string): [string, string][] {
  const section = wrapper
    .findAll('section')
    .find((candidate) => candidate.find('h2').exists() && candidate.get('h2').text() === heading)
  if (!section) throw new Error(`no section "${heading}"`)
  return section.findAll('dl > div').map((row) => [row.get('dt').text(), row.get('dd').text()])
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

describe('EmployeeProfilePage', () => {
  it('shows HR every field, with Restricted values masked to their hints', async () => {
    serve({
      [EMPLOYEE]: () => json(200, HR_VIEW),
      [MANAGER]: () => json(200, MANAGER_VIEW),
    })
    const wrapper = await open()

    expect(wrapper.get('h1').text()).toBe('Diya Nair')
    expect(wrapper.get('nav[aria-label="Breadcrumb"]').text()).toBe('Employees / Diya Nair')
    expect(wrapper.get('section[aria-label="Identity"]').text()).toContain(
      'Software Engineer · Engineering · Reports to Aarav Mehta',
    )
    expect(definitions(wrapper, 'Details')).toEqual([
      ['Employee code', 'EMP-0001'],
      ['Work email', 'diya@example.test'],
      ['Designation', 'Software Engineer'],
      ['Department', 'Engineering'],
      ['Location', 'Pune office'],
      ['Manager', 'Aarav Mehta'],
      ['Employment type', 'Full time'],
      ['Phone', '+919800000210'],
      ['Date of joining', '5 Jan 2026'],
      ['Exit date', '15 Jan 2027'],
      ['Exit reason', 'Relocating'],
    ])
    expect(definitions(wrapper, 'Restricted')).toEqual([
      ['Date of birth', '••••••••(Restricted, masked)'],
      ['Gender', 'Not recorded'],
      ['Personal address', 'Not recorded'],
      ['Emergency contact', 'Not recorded'],
      ['PAN', '••••234F(Restricted, masked)'],
      ['UAN', 'Not recorded'],
      ['ESI number', 'Not recorded'],
      ['Bank account', '••••4821(Restricted, masked)'],
      ['Bank IFSC', 'Not recorded'],
    ])
  })

  it('shows only directory fields, and says who sees Restricted details', async () => {
    serve({
      [EMPLOYEE]: () => json(200, DIRECTORY_VIEW),
      [MANAGER]: () => problem(404, 'not-found'),
    })
    const wrapper = await open()

    expect(definitions(wrapper, 'Details').map(([label]) => label)).toEqual([
      'Employee code',
      'Work email',
      'Designation',
      'Department',
      'Location',
      'Manager',
      'Employment type',
    ])
    expect(definitions(wrapper, 'Details')).toContainEqual(['Manager', '—'])
    expect(wrapper.text()).toContain(
      'Personal and statutory details are visible to HR and the employee only.',
    )
  })

  it('says when the employee does not exist or is hidden', async () => {
    serve({ [EMPLOYEE]: () => problem(404, 'not-found') })
    const wrapper = await open()

    expect(wrapper.get('h1').text()).toBe('Employee not found')
    expect(wrapper.get('a').attributes('href')).toBe('/employees')
  })

  it('shows the request ID and retries after a failure', async () => {
    const answers = [problem(500, 'internal'), json(200, HR_VIEW)]
    serve({
      [EMPLOYEE]: () => answers.shift() ?? json(200, HR_VIEW),
      [MANAGER]: () => json(200, MANAGER_VIEW),
    })
    const wrapper = await open()

    expect(wrapper.get('[role="alert"]').text()).toContain('req-42')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('Diya Nair')
  })
})
