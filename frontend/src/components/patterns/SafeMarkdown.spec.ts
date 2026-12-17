import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import SafeMarkdown from './SafeMarkdown.vue'

describe('SafeMarkdown', () => {
  it('renders headings below the page title, lists and bold text', () => {
    const wrapper = mount(SafeMarkdown, {
      props: { source: '# Notice\n\n## Data\n\n- **Account**: email' },
    })
    expect(wrapper.get('h2').text()).toBe('Notice')
    expect(wrapper.get('h3').text()).toBe('Data')
    expect(wrapper.get('li strong').text()).toBe('Account')
  })

  it('shows HTML in the source as text, never as markup', () => {
    const wrapper = mount(SafeMarkdown, { props: { source: '<img src=x onerror=alert(1)>' } })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toBe('<img src=x onerror=alert(1)>')
  })
})
