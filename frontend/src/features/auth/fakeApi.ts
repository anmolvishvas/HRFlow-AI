/** Test helpers: synthetic API responses for the auth specs (AGENTS §8.2: synthetic data only). */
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
