import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import HfBadge from './HfBadge.vue'

describe('HfBadge', () => {
  it('renders a dot so state is not conveyed by colour alone', () => {
    const wrapper = mount(HfBadge, { props: { tone: 'success' }, slots: { default: 'Approved' } })
    expect(wrapper.find('[aria-hidden="true"]').exists()).toBe(true)
    expect(wrapper.attributes('data-tone')).toBe('success')
    expect(wrapper.text()).toBe('Approved')
  })
})
