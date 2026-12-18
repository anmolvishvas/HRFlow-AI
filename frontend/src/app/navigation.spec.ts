import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { visibleNavigation } from './navigation'
import { routes } from './router'

const router = createRouter({ history: createMemoryHistory(), routes })

function labels(can: (permission: string) => boolean) {
  return visibleNavigation(router, can).map((group) => ({
    heading: group.heading,
    items: group.items.map((item) => item.label),
  }))
}

describe('visibleNavigation', () => {
  it('shows the platform group to a user who can manage tenants', () => {
    expect(labels((permission) => permission === 'platform.tenant.manage')).toEqual([
      { heading: null, items: ['Home'] },
      { heading: 'Platform', items: ['Tenants'] },
    ])
  })

  it('shows the employees directory to a user who can read it', () => {
    expect(labels((permission) => permission === 'employees.directory.read')).toEqual([
      { heading: null, items: ['Home'] },
      { heading: 'People ops', items: ['Employees'] },
    ])
  })

  it('leaves out a group with no permitted items', () => {
    expect(labels(() => false)).toEqual([{ heading: null, items: ['Home'] }])
  })

  it('points every item at an existing route', () => {
    for (const group of visibleNavigation(router, () => true)) {
      for (const item of group.items) {
        expect(router.hasRoute(item.route)).toBe(true)
      }
    }
  })
})
