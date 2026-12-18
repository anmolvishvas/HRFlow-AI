/**
 * The sidebar (DESIGN §4.2, §4.3): grouped destinations, each shown only to
 * users who hold its route's `meta.permission`. Items are added here as their
 * screens are built; a group with no visible items is not rendered.
 */
import { Building2, House, Users } from '@lucide/vue'
import type { Component } from 'vue'
import type { Router } from 'vue-router'

export interface NavItem {
  label: string
  /** The route name; its `meta.permission` decides who sees the item. */
  route: string
  icon: Component
}

export interface NavGroup {
  /** Null for the ungrouped items at the top (Home). */
  heading: string | null
  items: NavItem[]
}

export const NAVIGATION: NavGroup[] = [
  { heading: null, items: [{ label: 'Home', route: 'home', icon: House }] },
  {
    heading: 'People ops',
    items: [{ label: 'Employees', route: 'employees', icon: Users }],
  },
  {
    heading: 'Platform',
    items: [{ label: 'Tenants', route: 'platform-tenants', icon: Building2 }],
  },
]

export function visibleNavigation(
  router: Router,
  can: (permission: string) => boolean,
): NavGroup[] {
  return NAVIGATION.map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      const permission = router.resolve({ name: item.route }).meta.permission
      return permission === undefined || can(permission)
    }),
  })).filter((group) => group.items.length > 0)
}
