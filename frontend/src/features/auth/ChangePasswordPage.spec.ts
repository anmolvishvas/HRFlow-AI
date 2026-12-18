import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bindSession } from '@/api/client'

import ChangePasswordPage from './ChangePasswordPage.vue'
import { ME, SUPER_ADMIN_FIRST_LOGIN, empty, json, problem } from './fakeApi'
import { fillAndSubmit, leaveField, mountPage } from './mountPage'
import { useSessionStore } from './session'

const CURRENT = 'bootstrap-river-lantern'
const NEW_PASSWORD = 'copper-meadow-signal'
const fetchMock = vi.fn<(request: Request) => Promise<Response>>()

async function open(me: unknown) {
  fetchMock.mockResolvedValueOnce(json(200, me))
  const session = useSessionStore()
  await session.loadMe()
  fetchMock.mockReset()
  const mounted = await mountPage(ChangePasswordPage, 'change-password', '/change-password')
  return { ...mounted, session }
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

describe('ChangePasswordPage', () => {
  it('posts the passwords and ends the session as a password change', async () => {
    const { wrapper, session } = await open(ME)
    fetchMock.mockResolvedValueOnce(empty(204))
    await fillAndSubmit(wrapper, [CURRENT, NEW_PASSWORD, NEW_PASSWORD])

    const request = fetchMock.mock.calls[0]?.[0]
    expect(request?.url).toMatch(/\/auth\/password\/change$/)
    expect(await request?.json()).toEqual({ current_password: CURRENT, new_password: NEW_PASSWORD })
    expect(session.status).toBe('signed-out')
    expect(session.endedBy).toBe('password-changed')
  })

  it('checks the fields before calling the API', async () => {
    const { wrapper } = await open(ME)
    await fillAndSubmit(wrapper, ['', 'short', 'different'])

    expect(wrapper.text()).toContain('Enter your current password.')
    expect(wrapper.text()).toContain('Use at least 10 characters.')
    expect(wrapper.text()).toContain('The passwords do not match.')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows a wrong current password on its field and keeps the session', async () => {
    const { wrapper, session } = await open(ME)
    fetchMock.mockResolvedValueOnce(
      problem(422, 'validation', [
        { field: 'current_password', code: 'incorrect', message: 'The password is incorrect.' },
      ]),
    )
    await fillAndSubmit(wrapper, ['wrong-password', NEW_PASSWORD, NEW_PASSWORD])

    expect(wrapper.findAll('input')[0]?.attributes('aria-invalid')).toBe('true')
    expect(wrapper.text()).toContain('The password is incorrect.')
    expect(wrapper.get('[role="alert"]').text()).toContain('Check the highlighted fields.')
    expect(session.signedIn).toBe(true)
  })

  it('keeps the server error when focus leaves the field, until the field changes', async () => {
    const { wrapper } = await open(ME)
    fetchMock.mockResolvedValueOnce(
      problem(422, 'validation', [
        { field: 'current_password', code: 'incorrect', message: 'The password is incorrect.' },
      ]),
    )
    await fillAndSubmit(wrapper, ['wrong-password', NEW_PASSWORD, NEW_PASSWORD])

    await leaveField(wrapper, 0)
    expect(wrapper.text()).toContain('The password is incorrect.')

    await wrapper.findAll('input')[0]?.setValue('another-try-here')
    await leaveField(wrapper, 0)
    expect(wrapper.text()).not.toContain('The password is incorrect.')
  })

  it('shows an unexpected failure with its request ID', async () => {
    const { wrapper, session } = await open(ME)
    fetchMock.mockResolvedValueOnce(problem(500, 'internal'))
    await fillAndSubmit(wrapper, [CURRENT, NEW_PASSWORD, NEW_PASSWORD])

    expect(wrapper.get('[role="alert"]').text()).toContain('req-42')
    expect(session.signedIn).toBe(true)
  })

  it('offers a way back to the app for a voluntary change', async () => {
    const { wrapper } = await open(ME)
    expect(wrapper.get('h1').text()).toBe('Change your password')
    expect(wrapper.get('a').text()).toBe('Cancel')
  })

  it('explains the forced change and offers only signing out', async () => {
    const { wrapper, session } = await open(SUPER_ADMIN_FIRST_LOGIN)
    expect(wrapper.get('h1').text()).toBe('Replace your temporary password')
    expect(wrapper.find('a').exists()).toBe(false)

    fetchMock.mockResolvedValueOnce(empty(204))
    const signOut = wrapper.findAll('button').find((button) => button.text() === 'Sign out')
    await signOut?.trigger('click')
    await vi.waitFor(() => {
      expect(session.endedBy).toBe('signed-out')
    })
    expect(fetchMock.mock.calls[0]?.[0].url).toMatch(/\/auth\/logout$/)
  })
})
