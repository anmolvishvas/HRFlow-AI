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

  it('describes the input with its hint and its error', () => {
    const wrapper = mount(HfInput, {
      props: {
        label: 'Password',
        modelValue: '',
        hint: 'At least 10 characters.',
        error: 'Too short.',
      },
    })
    const ids = (wrapper.get('input').attributes('aria-describedby') ?? '').split(' ')
    expect(ids.map((id) => wrapper.get(`#${id}`).text())).toEqual([
      'At least 10 characters.',
      'Too short.',
    ])
  })

  it('reports blur, so forms can validate on leaving a field', async () => {
    const wrapper = mount(HfInput, { props: { label: 'Email', modelValue: undefined } })
    await wrapper.get('input').trigger('blur')
    expect(wrapper.emitted('blur')).toHaveLength(1)
  })
})
