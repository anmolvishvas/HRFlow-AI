/** Test helper: mounts a sign-in page at a URL, with stub routes for its links. */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { expect, vi } from 'vitest'
import type { Component } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

const STUB = { template: '<p />' }

export async function mountPage(
  page: Component,
  name: string,
  url: string,
): Promise<{ wrapper: VueWrapper; router: Router }> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: `/${name}`, name, component: page },
      ...['login', 'forgot-password', 'home']
        .filter((other) => other !== name)
        .map((other) => ({
          path: other === 'home' ? '/' : `/${other}`,
          name: other,
          component: STUB,
        })),
    ],
  })
  await router.push(url)
  const wrapper = mount(page, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  return { wrapper, router }
}

/** Types into the inputs in order, submits the form and waits for the submit to settle. */
export async function fillAndSubmit(wrapper: VueWrapper, values: string[]): Promise<void> {
  const inputs = wrapper.findAll('input')
  for (const [index, value] of values.entries()) {
    await inputs[index]?.setValue(value)
  }
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  // VeeValidate validates asynchronously; the submit button is busy until it is done.
  await vi.waitFor(() => {
    expect(wrapper.find('button[aria-busy]').exists()).toBe(false)
  })
  await flushPromises()
}

/**
 * Moves focus out of an input, as happens when Enter submits the form and the error
 * summary takes focus; waits for the blur validation to finish.
 */
export async function leaveField(wrapper: VueWrapper, index: number): Promise<void> {
  await wrapper.findAll('input')[index]?.trigger('blur')
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await flushPromises()
}
