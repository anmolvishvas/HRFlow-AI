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
/** Why the last session ended: decides where the app goes next (router.ts). */
export type SessionEnd = 'expired' | 'signed-out' | 'password-changed'

export const useSessionStore = defineStore('session', () => {
  const accessToken = ref<string | null>(null)
  const user = ref<Me | null>(null)
  const status = ref<SessionStatus>('unknown')
  const endedBy = ref<SessionEnd | null>(null)
  /**
   * DESIGN §9.3: the session ran out while the user was working. The user and the
   * page stay as they are, so nothing unsaved is lost, until the user signs in again
   * (SessionExpiredDialog) or signs out.
   */
  const expired = ref(false)

  let refreshing: Promise<boolean> | null = null
  let restoring: Promise<void> | null = null

  const signedIn = computed(() => status.value === 'signed-in')

  /** API-17: a Super Admin must replace the bootstrap password before anything else. */
  const mustChangePassword = computed(() => user.value?.password_change_required === true)
  /** FR-CMP-01: tenant users acknowledge the current notice first (Super Admins have none). */
  const mustAcknowledgeNotice = computed(
    () => user.value?.privacy_notice != null && !user.value.privacy_notice.acknowledged,
  )

  function clear(reason: SessionEnd): void {
    endedBy.value = reason
    expired.value = false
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
      if (status.value === 'signed-in') {
        expired.value = true
        accessToken.value = null
      } else {
        clear('expired')
      }
      return false
    }
    accessToken.value = data.access_token
    return true
  }

  /** One refresh at a time: concurrent 401s share the same rotation. */
  function refresh(): Promise<boolean> {
    // The refresh cookie was already refused: only signing in again helps.
    if (expired.value) {
      return Promise.resolve(false)
    }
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
    })().catch(() => {
      clear('expired')
    })
    return restoring
  }

  /** FR-AUTH-01. Throws an ApiError on failure; the caller shows a generic message. */
  async function signIn(email: string, password: string): Promise<void> {
    const token = unwrap(await api.POST('/auth/login', { body: { email, password } }))
    accessToken.value = token.access_token
    expired.value = false
    try {
      await loadMe()
    } catch (error) {
      clear('expired')
      throw error
    }
  }

  /**
   * Ends the session on the server first: if that fails, the refresh cookie would
   * still sign the user back in, so the session is kept and the error thrown.
   */
  async function signOut(): Promise<void> {
    unwrap(await api.POST('/auth/logout', { headers: CSRF_HEADERS }))
    clear('signed-out')
  }

  /**
   * After a password change: the server has already ended every session of this
   * user (token version bumped, refresh tokens revoked), so only local state is left.
   */
  function endLocally(): void {
    clear('password-changed')
  }

  /** Sign out from an expired session: the server already refused its refresh cookie. */
  function leaveExpired(): void {
    clear('signed-out')
  }

  bindSession({ accessToken: () => accessToken.value, refresh })

  return {
    accessToken,
    user,
    status,
    endedBy,
    expired,
    signedIn,
    mustChangePassword,
    mustAcknowledgeNotice,
    loadMe,
    refresh,
    restore,
    signIn,
    signOut,
    endLocally,
    leaveExpired,
  }
})
