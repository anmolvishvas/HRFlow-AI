/** Test helpers: synthetic API responses for the auth specs (AGENTS §8.2: synthetic data only). */
import { useSessionStore } from './session'

export const TOKEN = { access_token: 'tok', token_type: 'bearer', expires_in: 900 }

export const ME = {
  id: '00000000-0000-4000-8000-000000000001',
  email: 'asha.rao@example.test',
  status: 'active',
  organisation: { id: '00000000-0000-4000-8000-0000000000aa', name: 'Northwind Labs' },
  roles: ['employee'],
  permissions: {},
  employee_id: null,
  privacy_notice: null,
  password_change_required: false,
}

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export function empty(status: number): Response {
  return new Response(null, { status })
}

export function problem(
  status: number,
  type: string,
  errors?: { field: string; code: string; message: string }[],
): Response {
  return new Response(
    JSON.stringify({
      type: `https://hrflow.app/problems/${type}`,
      title: type,
      status,
      request_id: 'req-42',
      ...(errors ? { errors } : {}),
    }),
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  )
}

/** A signed-in tenant user who has not acknowledged the current privacy notice. */
export const ME_NOTICE_PENDING = {
  ...ME,
  privacy_notice: { notice_version: '2026-12-v1', acknowledged: false, acknowledged_at: null },
}

/** A Super Admin still on the bootstrap password (API-17). */
export const SUPER_ADMIN_FIRST_LOGIN = {
  ...ME,
  id: '00000000-0000-4000-8000-000000000099',
  email: 'platform.operator@example.test',
  organisation: null,
  roles: ['super_admin'],
  privacy_notice: null,
  password_change_required: true,
}

/** A Super Admin after the first password change. */
export const SUPER_ADMIN = {
  ...SUPER_ADMIN_FIRST_LOGIN,
  permissions: { 'platform.tenant.manage': ['platform'] },
  password_change_required: false,
}

/** Signs the session store in as `me` without going through the sign-in API. */
export async function signInAs(
  me: unknown,
  fetchMock: { mockResolvedValueOnce: (response: Response) => unknown },
): Promise<void> {
  fetchMock.mockResolvedValueOnce(json(200, me))
  await useSessionStore().loadMe()
}
