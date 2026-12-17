import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { empty, problem } from './fakeApi'
import ForgotPasswordPage from './ForgotPasswordPage.vue'
import { fillAndSubmit, mountPage } from './mountPage'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('ForgotPasswordPage', () => {
  it('checks the email before calling the API', async () => {
    const { wrapper } = await mountPage(ForgotPasswordPage, 'forgot-password', '/forgot-password')
    await fillAndSubmit(wrapper, ['not-an-email'])

    expect(wrapper.text()).toContain('Enter a valid email address')
    expect(document.activeElement?.getAttribute('role')).toBe('alert')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows the same confirmation whatever the answer is about the account', async () => {
    fetchMock.mockResolvedValueOnce(empty(202))
    const { wrapper } = await mountPage(ForgotPasswordPage, 'forgot-password', '/forgot-password')
    await fillAndSubmit(wrapper, ['  asha.rao@example.test '])

    const request = fetchMock.mock.calls[0]?.[0]
    expect(await request?.json()).toEqual({ email: 'asha.rao@example.test' })
    expect(wrapper.get('[role="status"]').text()).toContain('If an account exists for that email')
    expect(wrapper.find('form').exists()).toBe(false)
  })

  it('explains the rate limit', async () => {
    fetchMock.mockResolvedValueOnce(problem(429, 'rate-limited'))
    const { wrapper } = await mountPage(ForgotPasswordPage, 'forgot-password', '/forgot-password')
    await fillAndSubmit(wrapper, ['asha.rao@example.test'])
    expect(wrapper.get('[role="alert"]').text()).toContain('Too many attempts')
  })
})
