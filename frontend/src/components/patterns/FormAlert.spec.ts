import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import FormAlert from './FormAlert.vue'

afterEach(() => {
  document.body.innerHTML = ''
})

describe('FormAlert', () => {
  it('is an alert that takes focus, with the request ID when given', () => {
    const wrapper = mount(FormAlert, {
      props: { requestId: 'req-7' },
      slots: { default: 'Something went wrong.' },
      attachTo: document.body,
    })
    expect(wrapper.attributes('role')).toBe('alert')
    expect(document.activeElement).toBe(wrapper.element)
    expect(wrapper.text()).toContain('Request ID: req-7')
  })

  it('announces success politely', () => {
    const wrapper = mount(FormAlert, { props: { tone: 'success' }, slots: { default: 'Done.' } })
    expect(wrapper.attributes('role')).toBe('status')
    expect(wrapper.classes()).toContain('bg-success-soft')
  })
})
