import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { empty, problem } from './fakeApi'
import { fillAndSubmit, leaveField, mountPage } from './mountPage'
import ResetPasswordPage from './ResetPasswordPage.vue'

const TOKEN_VALUE = 'Zm9vYmFyLXN5bnRoZXRpYy1yZXNldC10b2tlbg'
const NEW_PASSWORD = 'copper-meadow-signal'
const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

function open() {
  return mountPage(ResetPasswordPage, 'reset-password', `/reset-password#token=${TOKEN_VALUE}`)
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('ResetPasswordPage', () => {
  it('posts the token from the link and removes it from the address bar', async () => {
    fetchMock.mockResolvedValueOnce(empty(204))
    const { wrapper, router } = await open()

    expect(router.currentRoute.value.hash).toBe('')
    await fillAndSubmit(wrapper, [NEW_PASSWORD, NEW_PASSWORD])

    expect(await fetchMock.mock.calls[0]?.[0].json()).toEqual({
      token: TOKEN_VALUE,
      new_password: NEW_PASSWORD,
    })
    expect(wrapper.get('[role="status"]').text()).toContain('Your password has been changed')
  })

  it('checks length and confirmation before calling the API', async () => {
    const { wrapper } = await open()
    await fillAndSubmit(wrapper, ['short', 'different'])

    expect(wrapper.text()).toContain('Use at least 10 characters.')
    expect(wrapper.text()).toContain('The passwords do not match.')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows the server password rule on the field', async () => {
    fetchMock.mockResolvedValueOnce(
      problem(422, 'validation', [
        { field: 'new_password', code: 'too_common', message: 'This password is too common.' },
      ]),
    )
    const { wrapper } = await open()
    await fillAndSubmit(wrapper, ['password1234', 'password1234'])

    const input = wrapper.findAll('input')[0]
    expect(input?.attributes('aria-invalid')).toBe('true')
    expect(wrapper.text()).toContain('This password is too common.')
  })

  it('keeps the server error when focus leaves the field, until the field changes', async () => {
    fetchMock.mockResolvedValueOnce(
      problem(422, 'validation', [
        { field: 'new_password', code: 'too_common', message: 'This password is too common.' },
      ]),
    )
    const { wrapper } = await open()
    await fillAndSubmit(wrapper, ['password1234', 'password1234'])

    await leaveField(wrapper, 0)
    expect(wrapper.text()).toContain('This password is too common.')

    await wrapper.findAll('input')[0]?.setValue('copper-meadow-signal')
    await leaveField(wrapper, 0)
    expect(wrapper.text()).not.toContain('This password is too common.')
  })

  it('offers a new link when the link is used or expired', async () => {
    fetchMock.mockResolvedValueOnce(
      problem(422, 'validation', [
        { field: 'token', code: 'invalid_or_expired', message: 'This link is invalid.' },
      ]),
    )
    const { wrapper } = await open()
    await fillAndSubmit(wrapper, [NEW_PASSWORD, NEW_PASSWORD])

    expect(wrapper.text()).toContain('This link is invalid or has expired.')
    expect(wrapper.get('a').text()).toBe('Ask for a new link')
  })

  it('shows the invalid-link state when the link has no token', async () => {
    const { wrapper } = await mountPage(ResetPasswordPage, 'reset-password', '/reset-password')
    expect(wrapper.text()).toContain('This link is invalid or has expired.')
    expect(wrapper.find('form').exists()).toBe(false)
  })
})
