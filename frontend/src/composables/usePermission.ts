/**
 * Permission checks for display only (AGENTS §7.2, DESIGN §4.2): the server
 * re-checks every call. Permissions come from `/me` as `{key: scopes[]}`.
 */
import { useSessionStore } from '@/features/auth/session'

export function usePermission(): { can: (permission: string) => boolean } {
  const session = useSessionStore()
  return {
    can: (permission) => (session.user?.permissions[permission]?.length ?? 0) > 0,
  }
}
