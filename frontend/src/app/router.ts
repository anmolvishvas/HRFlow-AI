/**
 * Routes. App pages sit under AppShell and need a session; sign-in pages sit under
 * AuthLayout. Permission guards per route (`meta.permission`, ARCHITECTURE §2.2)
 * arrive with the navigation.
 */
import {
  createRouter,
  createWebHistory,
  type RouteRecordSingleView,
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
  }
}

/** A sign-in page in AuthLayout. Each has its own record, so none of them matches `/`. */
function authPage(
  path: string,
  name: string,
  page: RouteRecordSingleView['component'],
): RouteRecordRaw {
  return {
    path,
    component: AuthLayout,
    meta: { guestOnly: true },
    children: [{ path: '', name, component: page }],
  }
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
  {
    path: '/',
    component: AppShell,
    meta: { requiresAuth: true },
    children: [
      { path: '', name: 'home', component: () => import('@/features/home/HomePage.vue') },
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
    return true
  })
}

export function createAppRouter(): Router {
  const router = createRouter({ history: createWebHistory(), routes })
  installSessionGuard(router)
  return router
}
