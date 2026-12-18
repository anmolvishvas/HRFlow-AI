import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AcceptInvitePage from './AcceptInvitePage.vue'
import { empty, json, problem } from './fakeApi'
import { fillAndSubmit, leaveField, mountPage } from './mountPage'

const TOKEN_VALUE = 'c3ludGhldGljLWludml0ZS10b2tlbi12YWx1ZQ'
const PASSWORD = 'copper-meadow-signal'
const INVITE = { email: 'asha.rao@example.test', organisation_name: 'Northwind Labs' }
const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

function open() {
  return mountPage(AcceptInvitePage, 'accept-invite', `/accept-invite#token=${TOKEN_VALUE}`)
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('AcceptInvitePage', () => {
  it('shows who the invite is for, then activates the account', async () => {
    fetchMock.mockResolvedValueOnce(json(200, INVITE)).mockResolvedValueOnce(empty(204))
    const { wrapper, router } = await open()

    expect(new URL(fetchMock.mock.calls[0]?.[0].url ?? '').pathname).toBe(
      `/api/v1/auth/invites/${TOKEN_VALUE}`,
    )
    expect(router.currentRoute.value.hash).toBe('')
    expect(wrapper.text()).toContain('Northwind Labs')
    expect(wrapper.text()).toContain('asha.rao@example.test')

    await fillAndSubmit(wrapper, [PASSWORD, PASSWORD])

    expect(await fetchMock.mock.calls[1]?.[0].json()).toEqual({
      token: TOKEN_VALUE,
      password: PASSWORD,
    })
    expect(wrapper.get('[role="status"]').text()).toContain('Your account is ready')
  })

  it('explains an unknown, used or expired invite', async () => {
    fetchMock.mockResolvedValueOnce(problem(404, 'not-found'))
    const { wrapper } = await open()
    expect(wrapper.text()).toContain('This invite link is invalid or has expired.')
    expect(wrapper.find('form').exists()).toBe(false)
  })

  it('lets the user retry when the invite cannot be checked', async () => {
    fetchMock
      .mockResolvedValueOnce(problem(500, 'internal'))
      .mockResolvedValueOnce(json(200, INVITE))
    const { wrapper } = await open()
    expect(wrapper.get('[role="alert"]').text()).toContain('Request ID: req-42')

    await wrapper.get('button').trigger('click')
    await vi.waitFor(() => {
      expect(wrapper.find('form').exists()).toBe(true)
    })
  })

  it('shows the server password rule on the field', async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, INVITE))
      .mockResolvedValueOnce(
        problem(422, 'validation', [
          { field: 'password', code: 'too_common', message: 'This password is too common.' },
        ]),
      )
    const { wrapper } = await open()
    await fillAndSubmit(wrapper, ['password1234', 'password1234'])
    expect(wrapper.text()).toContain('This password is too common.')
  })

  it('keeps the server error when focus leaves the field, until the field changes', async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, INVITE))
      .mockResolvedValueOnce(
        problem(422, 'validation', [
          { field: 'password', code: 'too_common', message: 'This password is too common.' },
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

  it('does not call the API when the link has no token', async () => {
    const { wrapper } = await mountPage(AcceptInvitePage, 'accept-invite', '/accept-invite')
    expect(wrapper.text()).toContain('This invite link is invalid or has expired.')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
