import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import HfButton from './HfButton.vue'

describe('HfButton', () => {
  it('defaults to a non-submitting button', () => {
    const wrapper = mount(HfButton, { slots: { default: 'Save' } })
    expect(wrapper.attributes('type')).toBe('button')
    expect(wrapper.text()).toBe('Save')
  })

  it('is disabled and busy while loading', () => {
    const wrapper = mount(HfButton, { props: { loading: true }, slots: { default: 'Save' } })
    expect(wrapper.attributes('disabled')).toBeDefined()
    expect(wrapper.attributes('aria-busy')).toBe('true')
  })

  it('applies the AI variant styling only when asked', () => {
    const wrapper = mount(HfButton, { props: { variant: 'ai' }, slots: { default: 'Ask' } })
    expect(wrapper.classes()).toContain('bg-ai')
  })
})
