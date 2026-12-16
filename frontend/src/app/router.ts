/**
 * Routes. Feature routes are added per module with `meta.permission` guards
 * (ARCHITECTURE §2.2) once authentication exists (Phase 3).
 */
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import AppShell from '@/layouts/AppShell.vue'

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: AppShell,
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

export const router = createRouter({ history: createWebHistory(), routes })
