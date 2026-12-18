import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession, type Schemas } from '@/api/client'
import { ME, json, problem, signInAs } from '@/features/auth/fakeApi'

import RestrictedDetails from './RestrictedDetails.vue'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null

const EMPLOYEE = '00000000-0000-4000-8000-000000000001'

const SUMMARY: Schemas['EmployeeSensitiveSummary'] = {
  pan_hint: '234F',
  uan_hint: null,
  esi_hint: null,
  bank_account_hint: '4821',
  recorded: ['pan', 'bank_account', 'emergency_contact'],
}

async function signIn(permissions: Record<string, string[]>): Promise<void> {
  await signInAs({ ...ME, permissions }, fetchMock)
  fetchMock.mockReset()
}

function open(): VueWrapper {
  mounted = mount(RestrictedDetails, {
    props: { employeeId: EMPLOYEE, summary: SUMMARY },
    attachTo: document.body,
  })
  return mounted
}

function row(wrapper: VueWrapper, label: string) {
  const found = wrapper
    .findAll('dl > div')
    .find((candidate) => candidate.get('dt').text() === label)
  if (!found) throw new Error(`no row "${label}"`)
  return found
}

async function clickIn(wrapper: VueWrapper, label: string, text: string): Promise<void> {
  const button = row(wrapper, label)
    .findAll('button')
    .find((candidate) => candidate.text() === text)
  if (!button) throw new Error(`no "${text}" in "${label}"`)
  await button.trigger('click')
  await flushPromises()
}

beforeEach(async () => {
  setActivePinia(createPinia())
  vi.stubGlobal('fetch', fetchMock)
  await signIn({ 'employees.sensitive.reveal': ['org'] })
})

afterEach(() => {
  mounted?.unmount()
  mounted = null
  bindSession(null)
  fetchMock.mockReset()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('RestrictedDetails', () => {
  it('offers "Reveal (logged)" on recorded fields only, and fetches nothing until asked', () => {
    const wrapper = open()

    expect(row(wrapper, 'PAN').text()).toContain('Reveal (logged)')
    expect(row(wrapper, 'UAN').find('button').exists()).toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('offers no reveal without the permission', async () => {
    await signIn({})
    const wrapper = open()

    expect(wrapper.find('button').exists()).toBe(false)
    expect(row(wrapper, 'PAN').text()).toContain('••••234F')
  })

  it('shows the revealed value for 60 seconds, then masks it again', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] })
    vi.setSystemTime(new Date(2026, 11, 18, 9, 14))
    fetchMock.mockResolvedValueOnce(json(200, { field: 'pan', value: 'ABCDE1234F' }))
    const wrapper = open()

    await clickIn(wrapper, 'PAN', 'Reveal (logged)')
    const request = fetchMock.mock.calls[0]?.[0]
    expect(request?.method).toBe('POST')
    expect(new URL(request?.url ?? '').pathname).toBe(
      `/api/v1/employees/${EMPLOYEE}/sensitive/pan/reveal`,
    )
    expect(row(wrapper, 'PAN').text()).toContain('ABCDE1234F')
    expect(row(wrapper, 'PAN').text()).toContain('Revealed 09:14 · logged')

    vi.advanceTimersByTime(59_000)
    await flushPromises()
    expect(row(wrapper, 'PAN').text()).toContain('ABCDE1234F')

    vi.advanceTimersByTime(1_000)
    await flushPromises()
    expect(row(wrapper, 'PAN').text()).not.toContain('ABCDE1234F')
    expect(row(wrapper, 'PAN').text()).toContain('••••234F')
  })

  it('masks again at once on Hide, and shows an emergency contact as text', async () => {
    fetchMock.mockResolvedValueOnce(
      json(200, {
        field: 'emergency_contact',
        value: { name: 'Ravi Nair', relation: 'Brother', phone: '+919800000111' },
      }),
    )
    const wrapper = open()

    await clickIn(wrapper, 'Emergency contact', 'Reveal (logged)')
    expect(row(wrapper, 'Emergency contact').text()).toContain('Ravi Nair (Brother), +919800000111')

    await clickIn(wrapper, 'Emergency contact', 'Hide')
    expect(row(wrapper, 'Emergency contact').text()).not.toContain('Ravi Nair')
  })

  it.each([
    [problem(429, 'rate-limited'), 'Too many reveals. Try again later.'],
    [problem(404, 'not-found'), 'No value is recorded.'],
    [problem(500, 'internal'), "Couldn't reveal. Request ID: req-42"],
  ])('explains a failed reveal and keeps the value masked', async (response, message) => {
    fetchMock.mockResolvedValueOnce(response)
    const wrapper = open()

    await clickIn(wrapper, 'Bank account', 'Reveal (logged)')
    expect(row(wrapper, 'Bank account').get('[role="alert"]').text()).toBe(message)
    expect(row(wrapper, 'Bank account').text()).toContain('••••4821')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
