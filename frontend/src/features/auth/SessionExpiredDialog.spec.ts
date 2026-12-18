import { DOMWrapper, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import { bindSession } from '@/api/client'

import { ME, TOKEN, json, problem, signInAs } from './fakeApi'
import SessionExpiredDialog from './SessionExpiredDialog.vue'
import { useSessionStore } from './session'

const fetchMock = vi.fn<(request: Request) => Promise<Response>>()
let mounted: VueWrapper | null = null

// A page with unsaved input under the dialog: signing in again must not lose it.
const Host = defineComponent(() => {
  const draft = ref('')
  return () => [
    h('input', {
      id: 'draft',
      value: draft.value,
      onInput: (e: Event) => (draft.value = (e.target as HTMLInputElement).value),
    }),
    h(SessionExpiredDialog),
  ]
})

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
})

async function mountSignedIn(): Promise<VueWrapper> {
  await signInAs(ME, fetchMock)
  mounted = mount(Host, { attachTo: document.body })
  await flushPromises()
  return mounted
}

async function expire(): Promise<void> {
  fetchMock.mockResolvedValueOnce(json(401, { type: 'x', title: 'x', status: 401 }))
  await useSessionStore().refresh()
  await flushPromises()
}

function dialog(): DOMWrapper<Element> | null {
  const element = document.querySelector('[role="dialog"]')
  return element ? new DOMWrapper(element) : null
}

function openDialog(): DOMWrapper<Element> {
  const found = dialog()
  if (!found) throw new Error('no dialog open')
  return found
}

async function signInWith(password: string): Promise<void> {
  await openDialog().find('input[type="password"]').setValue(password)
  await openDialog().find('form').trigger('submit')
  await flushPromises()
}

function lastRequest(): Request | undefined {
  return fetchMock.mock.calls.at(-1)?.[0]
}

describe('SessionExpiredDialog', () => {
  it('stays hidden while the session is valid', async () => {
    await mountSignedIn()
    expect(dialog()).toBeNull()
  })

  it("asks the same user to sign in again and can't be dismissed", async () => {
    await mountSignedIn()
    await expire()
    expect(openDialog().text()).toContain('Your session has expired')
    expect(openDialog().text()).toContain(`Signed in as ${ME.email}`)

    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
    )
    await flushPromises()
    expect(dialog()).not.toBeNull()
  })

  it('asks for the password before sending anything', async () => {
    await mountSignedIn()
    await expire()
    const sent = fetchMock.mock.calls.length
    await signInWith('')
    expect(openDialog().text()).toContain('Enter your password.')
    expect(fetchMock.mock.calls.length).toBe(sent)
  })

  it('signs the same user in again and keeps unsaved input on the page', async () => {
    const wrapper = await mountSignedIn()
    await wrapper.find('#draft').setValue('half-written note')
    await expire()

    fetchMock.mockResolvedValueOnce(json(200, TOKEN)).mockResolvedValueOnce(json(200, ME))
    await signInWith('copper-meadow-signal')

    const login = fetchMock.mock.calls.at(-2)?.[0]
    expect(login?.url).toContain('/auth/login')
    expect(await login?.json()).toEqual({ email: ME.email, password: 'copper-meadow-signal' })
    expect(dialog()).toBeNull()
    expect(useSessionStore().expired).toBe(false)
    expect((wrapper.find('#draft').element as HTMLInputElement).value).toBe('half-written note')
  })

  it('keeps the dialog open with one generic message on a wrong password', async () => {
    await mountSignedIn()
    await expire()
    fetchMock.mockResolvedValueOnce(problem(401, 'unauthenticated'))
    await signInWith('not-the-password')
    expect(openDialog().find('[role="alert"]').text()).toBe('Email or password is incorrect.')
    expect(useSessionStore().expired).toBe(true)
  })

  it('shows the request ID when signing in fails unexpectedly', async () => {
    await mountSignedIn()
    await expire()
    fetchMock.mockResolvedValueOnce(problem(500, 'internal'))
    await signInWith('copper-meadow-signal')
    expect(openDialog().find('[role="alert"]').text()).toContain('req-42')
  })

  it('signs out without calling the server, whose cookie is already refused', async () => {
    await mountSignedIn()
    await expire()
    const sent = fetchMock.mock.calls.length
    const signOut = openDialog()
      .findAll('button')
      .find((b) => b.text() === 'Sign out')
    await signOut?.trigger('click')
    await flushPromises()
    expect(dialog()).toBeNull()
    expect(useSessionStore().status).toBe('signed-out')
    expect(fetchMock.mock.calls.length).toBe(sent)
    expect(lastRequest()?.url).toContain('/auth/refresh')
  })
})
