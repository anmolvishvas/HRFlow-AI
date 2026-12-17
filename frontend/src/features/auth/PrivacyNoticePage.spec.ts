import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession } from '@/api/client'

import { ME, ME_NOTICE_PENDING, empty, json, problem } from './fakeApi'
import { mountPage } from './mountPage'
import PrivacyNoticePage from './PrivacyNoticePage.vue'
import { useSessionStore } from './session'

const NOTICE = {
  version: '2026-12-v1',
  body: '# Privacy notice\n\n## How we use your data\n\nWe keep **payroll** records for the period the law requires.',
  acknowledged_at: null,
}
const ACKNOWLEDGED = {
  ...ME,
  privacy_notice: {
    notice_version: '2026-12-v1',
    acknowledged: true,
    acknowledged_at: '2026-12-17T09:00:00Z',
  },
}
const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

/** Signs in as `me`, then opens the page; `responses` answer the page's requests in order. */
async function open(me: unknown, responses: Response[], url = '/privacy-notice') {
  fetchMock.mockResolvedValueOnce(json(200, me))
  await useSessionStore().loadMe()
  for (const response of responses) {
    fetchMock.mockResolvedValueOnce(response)
  }
  return mountPage(PrivacyNoticePage, 'privacy-notice', url)
}

function button(wrapper: Awaited<ReturnType<typeof open>>['wrapper'], text: string) {
  const found = wrapper.findAll('button').find((candidate) => candidate.text() === text)
  if (!found) throw new Error(`no button "${text}"`)
  return found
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

describe('PrivacyNoticePage', () => {
  it('shows the notice, rendered from Markdown', async () => {
    const responses = [json(200, NOTICE)]
    const { wrapper } = await open(ME_NOTICE_PENDING, responses)

    expect(wrapper.text()).toContain('Version 2026-12-v1')
    // The notice's own title is not repeated under the page heading.
    expect(wrapper.findAll('h1, h2, h3').map((heading) => heading.text())).toEqual([
      'Privacy notice',
      'How we use your data',
    ])
    expect(wrapper.get('strong').text()).toBe('payroll')
  })

  it('acknowledges the version shown, reloads the user and returns to the page', async () => {
    const responses = [json(200, NOTICE), empty(204), json(200, ACKNOWLEDGED)]
    const { wrapper, router } = await open(
      ME_NOTICE_PENDING,
      responses,
      '/privacy-notice?redirect=/login',
    )
    await button(wrapper, 'Acknowledge and continue').trigger('click')
    await flushPromises()

    const acknowledge = fetchMock.mock.calls[2]?.[0]
    expect(acknowledge?.url).toMatch(/\/privacy-notice\/acknowledge$/)
    expect(await acknowledge?.json()).toEqual({ notice_version: '2026-12-v1' })
    expect(useSessionStore().mustAcknowledgeNotice).toBe(false)
    expect(router.currentRoute.value.name).toBe('login')
  })

  it('does not follow a redirect to another site', async () => {
    const responses = [json(200, NOTICE), empty(204), json(200, ACKNOWLEDGED)]
    const { wrapper, router } = await open(
      ME_NOTICE_PENDING,
      responses,
      '/privacy-notice?redirect=//evil.example.test',
    )
    await button(wrapper, 'Acknowledge and continue').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('home')
  })

  it('reloads the notice when a newer version was released meanwhile', async () => {
    const newer = { ...NOTICE, version: '2026-12-v2', body: 'Updated text.' }
    const responses = [json(200, NOTICE), problem(409, 'conflict'), json(200, newer)]
    const { wrapper, router } = await open(ME_NOTICE_PENDING, responses)
    await button(wrapper, 'Acknowledge and continue').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Version 2026-12-v2')
    expect(wrapper.text()).toContain('Updated text.')
    expect(wrapper.get('[role="alert"]').text()).toContain('The notice has just been updated')
    expect(router.currentRoute.value.name).toBe('privacy-notice')

    // The next acknowledgement is for the version now on screen.
    fetchMock.mockResolvedValueOnce(empty(204)).mockResolvedValueOnce(json(200, ACKNOWLEDGED))
    await button(wrapper, 'Acknowledge and continue').trigger('click')
    await flushPromises()
    expect(await fetchMock.mock.calls[4]?.[0].json()).toEqual({ notice_version: '2026-12-v2' })
  })

  it('offers a retry when the notice cannot be loaded', async () => {
    const responses = [problem(500, 'internal'), json(200, NOTICE)]
    const { wrapper } = await open(ME_NOTICE_PENDING, responses)

    expect(wrapper.get('[role="alert"]').text()).toContain("We couldn't load the privacy notice.")
    expect(wrapper.get('[role="alert"]').text()).toContain('req-42')
    await button(wrapper, 'Try again').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Version 2026-12-v1')
  })

  it('lets the user sign out instead of acknowledging', async () => {
    const responses = [json(200, NOTICE), empty(204)]
    const { wrapper } = await open(ME_NOTICE_PENDING, responses)
    await button(wrapper, 'Sign out').trigger('click')
    await flushPromises()

    expect(fetchMock.mock.calls[2]?.[0].url).toMatch(/\/auth\/logout$/)
    expect(useSessionStore().endedBy).toBe('signed-out')
  })

  it('shows an acknowledged notice for reading only', async () => {
    const responses = [json(200, { ...NOTICE, acknowledged_at: '2026-12-17T09:00:00Z' })]
    const { wrapper, router } = await open(ACKNOWLEDGED, responses)

    expect(wrapper.text()).toContain('You have acknowledged this version')
    expect(wrapper.findAll('button').map((candidate) => candidate.text())).toEqual(['Go to Home'])
    await button(wrapper, 'Go to Home').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('home')
  })
})
