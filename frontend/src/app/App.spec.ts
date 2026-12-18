import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import SessionExpiredDialog from '@/features/auth/SessionExpiredDialog.vue'

import App from './App.vue'

describe('App', () => {
  it('holds the session-expired dialog over every page (DESIGN §9.3)', () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [] })
    const wrapper = mount(App, { global: { plugins: [createPinia(), router] } })
    expect(wrapper.findComponent(SessionExpiredDialog).exists()).toBe(true)
    wrapper.unmount()
  })
})
