/**
 * The session (ARCHITECTURE §5.1, §7.1): the access token, kept in memory only,
 * and the signed-in user from `/me`. Nothing here is persisted: a page reload
 * restores the session through the refresh cookie.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, bindSession, CSRF_HEADERS, unwrap, type Schemas } from '@/api/client'

export type Me = Schemas['MeResponse']
export type SessionStatus = 'unknown' | 'signed-in' | 'signed-out'

export const useSessionStore = defineStore('session', () => {
  const accessToken = ref<string | null>(null)
  const user = ref<Me | null>(null)
  const status = ref<SessionStatus>('unknown')

  let refreshing: Promise<boolean> | null = null
  let restoring: Promise<void> | null = null

  const signedIn = computed(() => status.value === 'signed-in')

  function clear(): void {
    accessToken.value = null
    user.value = null
    status.value = 'signed-out'
  }

  async function loadMe(): Promise<void> {
    user.value = unwrap(await api.GET('/me'))
    status.value = 'signed-in'
  }

  async function requestRefresh(): Promise<boolean> {
    const { data, response } = await api.POST('/auth/refresh', { headers: CSRF_HEADERS })
    if (!response.ok || !data) {
      clear()
      return false
    }
    accessToken.value = data.access_token
    return true
  }

  /** One refresh at a time: concurrent 401s share the same rotation. */
  function refresh(): Promise<boolean> {
    refreshing ??= requestRefresh().finally(() => {
      refreshing = null
    })
    return refreshing
  }

  /** On first navigation: a refresh cookie, if still valid, signs the user back in. */
  function restore(): Promise<void> {
    restoring ??= (async () => {
      if (status.value === 'unknown' && (await refresh())) {
        await loadMe()
      }
    })().catch(clear)
    return restoring
  }

  /** FR-AUTH-01. Throws an ApiError on failure; the caller shows a generic message. */
  async function signIn(email: string, password: string): Promise<void> {
    const token = unwrap(await api.POST('/auth/login', { body: { email, password } }))
    accessToken.value = token.access_token
    try {
      await loadMe()
    } catch (error) {
      clear()
      throw error
    }
  }

  /**
   * Ends the session on the server first: if that fails, the refresh cookie would
   * still sign the user back in, so the session is kept and the error thrown.
   */
  async function signOut(): Promise<void> {
    unwrap(await api.POST('/auth/logout', { headers: CSRF_HEADERS }))
    clear()
  }

  bindSession({ accessToken: () => accessToken.value, refresh })

  return { accessToken, user, status, signedIn, refresh, restore, signIn, signOut }
})
