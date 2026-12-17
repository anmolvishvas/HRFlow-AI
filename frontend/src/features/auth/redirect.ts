/**
 * Where to go after sign-in. Only same-app paths are accepted, so a crafted
 * `?redirect=` cannot send the user to another site (open redirect).
 */
export function safeRedirect(value: unknown): string {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//')) {
    return '/'
  }
  return value.includes('\\') ? '/' : value
}
