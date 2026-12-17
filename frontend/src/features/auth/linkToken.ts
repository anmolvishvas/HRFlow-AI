/**
 * Reads the token from an emailed link (`/reset-password#token=…`, API-13) and
 * removes it from the address bar and history, so it is not left on screen or
 * in the browser history. A reload then shows the page's invalid-link state;
 * the email link still works.
 */
import type { RouteLocationNormalizedLoaded, Router } from 'vue-router'

const TOKEN_FRAGMENT = /^#token=([A-Za-z0-9_-]{1,128})$/

export function takeLinkToken(route: RouteLocationNormalizedLoaded, router: Router): string | null {
  const token = TOKEN_FRAGMENT.exec(route.hash)?.[1] ?? null
  if (route.hash) {
    void router.replace({ path: route.path, query: route.query, hash: '' })
  }
  return token
}
