/**
 * Routes. App pages sit under AppShell and need a session; sign-in pages sit under
 * AuthLayout. A route's `meta.permission` hides it from the sidebar and shows
 * the 403 state to users without it (AppShell); the server re-checks every call.
 */
import { watch } from 'vue'
import {
  createRouter,
  createWebHistory,
  type RouteRecordSingleView,
  type RouteMeta,
  type RouteRecordRaw,
  type Router,
} from 'vue-router'

import { safeRedirect } from '@/features/auth/redirect'
import { useSessionStore } from '@/features/auth/session'
import AppShell from '@/layouts/AppShell.vue'
import AuthLayout from '@/layouts/AuthLayout.vue'

declare module 'vue-router' {
  interface RouteMeta {
    /** Needs a signed-in user; others are sent to sign-in and brought back after. */
    requiresAuth?: boolean
    /** Sign-in pages: a signed-in user is sent on to the app. */
    guestOnly?: boolean
    /** AuthLayout pages with long text, such as the privacy notice. */
    wide?: boolean
    /** The permission key (`/me` permissions) the page needs, for display only. */
    permission?: string
  }
}

/**
 * A page in AuthLayout: by default a sign-in page. Each has its own record, so
 * none of them matches `/`.
 */
function authPage(
  path: string,
  name: string,
  page: RouteRecordSingleView['component'],
  meta: RouteMeta = { guestOnly: true },
): RouteRecordRaw {
  return { path, component: AuthLayout, meta, children: [{ path: '', name, component: page }] }
}

export const routes: RouteRecordRaw[] = [
  authPage('/login', 'login', () => import('@/features/auth/LoginPage.vue')),
  authPage(
    '/forgot-password',
    'forgot-password',
    () => import('@/features/auth/ForgotPasswordPage.vue'),
  ),
  // API-13, API-14: the emailed links land here, with the token in the URL fragment.
  authPage(
    '/reset-password',
    'reset-password',
    () => import('@/features/auth/ResetPasswordPage.vue'),
  ),
  authPage('/accept-invite', 'accept-invite', () => import('@/features/auth/AcceptInvitePage.vue')),
  // Account gates: signed in, but before the app (installSessionGuard).
  authPage(
    '/change-password',
    'change-password',
    () => import('@/features/auth/ChangePasswordPage.vue'),
    { requiresAuth: true },
  ),
  authPage(
    '/privacy-notice',
    'privacy-notice',
    () => import('@/features/auth/PrivacyNoticePage.vue'),
    { requiresAuth: true, wide: true },
  ),
  {
    path: '/',
    component: AppShell,
    meta: { requiresAuth: true },
    children: [
      { path: '', name: 'home', component: () => import('@/features/home/HomePage.vue') },
      {
        path: 'platform/tenants',
        name: 'platform-tenants',
        component: () => import('@/features/platform/TenantsPage.vue'),
        meta: { permission: 'platform.tenant.manage' },
      },
      {
        path: 'employees',
        name: 'employees',
        component: () => import('@/features/employees/EmployeesDirectoryPage.vue'),
        meta: { permission: 'employees.directory.read' },
      },
      {
        path: 'employees/:id',
        name: 'employee-profile',
        component: () => import('@/features/employees/EmployeeProfilePage.vue'),
        meta: { permission: 'employees.directory.read' },
      },
      {
        path: ':pathMatch(.*)*',
        name: 'not-found',
        component: () => import('@/features/system/NotFoundPage.vue'),
      },
    ],
  },
]

export function installSessionGuard(router: Router): void {
  router.beforeEach(async (to) => {
    const session = useSessionStore()
    await session.restore()
    if (to.meta.requiresAuth && !session.signedIn) {
      return { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
    }
    if (to.meta.guestOnly && session.signedIn) {
      return safeRedirect(to.query.redirect)
    }
    // API-17: nothing opens until a Super Admin replaces the bootstrap password.
    if (session.mustChangePassword && to.name !== 'change-password') {
      return { name: 'change-password' }
    }
    // FR-CMP-01: the server refuses other routes until the notice is acknowledged
    // (API §3.2 step 4); changing the password stays possible.
    const gatePages = ['privacy-notice', 'change-password']
    if (session.mustAcknowledgeNotice && !gatePages.includes(String(to.name))) {
      return { name: 'privacy-notice', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
    }
    // Super Admins have no privacy notice (API-17).
    if (to.name === 'privacy-notice' && session.signedIn && !session.user?.privacy_notice) {
      return { name: 'home' }
    }
    return true
  })
}

/**
 * When a session ends while an app page is open, go to sign-in: back to the same
 * page if it expired, with a confirmation after a password change.
 */
export function installSessionEndRedirect(router: Router): void {
  const session = useSessionStore()
  watch(
    () => session.status,
    (status) => {
      const route = router.currentRoute.value
      if (status !== 'signed-out' || !route.meta.requiresAuth) {
        return
      }
      let query = {}
      if (session.endedBy === 'password-changed') {
        query = { changed: '1' }
      } else if (session.endedBy === 'expired' && route.fullPath !== '/') {
        query = { redirect: route.fullPath }
      }
      void router.replace({ name: 'login', query })
    },
  )
}

export function createAppRouter(): Router {
  const router = createRouter({ history: createWebHistory(), routes })
  installSessionGuard(router)
  installSessionEndRedirect(router)
  return router
}
