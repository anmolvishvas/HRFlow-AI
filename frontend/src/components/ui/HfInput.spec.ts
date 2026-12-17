import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import HfInput from './HfInput.vue'

describe('HfInput', () => {
  it('labels the input', () => {
    const wrapper = mount(HfInput, { props: { label: 'Email', modelValue: '' } })
    const input = wrapper.get('input')
    expect(wrapper.get('label').attributes('for')).toBe(input.attributes('id'))
    expect(input.attributes('aria-invalid')).toBeUndefined()
  })

  it('links an error message to the input', () => {
    const wrapper = mount(HfInput, {
      props: { label: 'Email', modelValue: '', error: 'Enter your email address.' },
    })
    const input = wrapper.get('input')
    const describedBy = input.attributes('aria-describedby')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(wrapper.get(`#${describedBy ?? ''}`).text()).toBe('Enter your email address.')
  })

  it('updates the model as the user types', async () => {
    const wrapper = mount(HfInput, { props: { label: 'Email', modelValue: '' } })
    await wrapper.get('input').setValue('asha.rao@example.test')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['asha.rao@example.test'])
  })
})
