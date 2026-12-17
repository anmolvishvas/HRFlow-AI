/**
 * API client (ARCHITECTURE §5, §7.1; API §2.7). Typed from the generated OpenAPI
 * schema (`pnpm api:generate`), so request and response shapes are never written
 * by hand (AGENTS §6.2).
 *
 * The session binds itself here (`bindSession`): every call carries the in-memory
 * access token, and a 401 triggers one silent refresh and one retry.
 */
import createClient from 'openapi-fetch'

import type { components, paths } from './schema'

export type Schemas = components['schemas']

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

/** Required on the cookie routes (`/auth/refresh`, `/auth/logout`) as CSRF defence. */
export const CSRF_HEADERS = { 'X-Requested-With': 'HRFlow' } as const

export interface Problem {
  type: string
  title: string
  status: number
  detail?: string
  request_id?: string | null
  errors?: { field: string; code: string; message: string }[]
}

const PROBLEM_BASE = 'https://hrflow.app/problems/'

export class ApiError extends Error {
  readonly status: number
  readonly problem: Problem | null

  constructor(status: number, problem: Problem | null) {
    super(problem?.title ?? `Request failed with status ${String(status)}`)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
  }

  get requestId(): string | null {
    return this.problem?.request_id ?? null
  }

  /** The problem type without its base URL, e.g. `rate-limited`. */
  get code(): string | null {
    const type = this.problem?.type
    return type?.startsWith(PROBLEM_BASE) ? type.slice(PROBLEM_BASE.length) : null
  }

  fieldErrors(): Record<string, string> {
    return Object.fromEntries((this.problem?.errors ?? []).map((e) => [e.field, e.message]))
  }
}

function isProblem(value: unknown): value is Problem {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as Partial<Problem>).type === 'string' &&
    typeof (value as Partial<Problem>).status === 'number'
  )
}

/** Turns an error body from openapi-fetch into an ApiError. */
export function toApiError(response: Response, body: unknown): ApiError {
  return new ApiError(response.status, isProblem(body) ? body : null)
}

/** Unwraps an openapi-fetch result: the data, or a thrown ApiError. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (!result.response.ok) {
    throw toApiError(result.response, result.error)
  }
  return result.data as T
}

export interface SessionHooks {
  accessToken: () => string | null
  /** Gets a new access token with the refresh cookie; false if the session is over. */
  refresh: () => Promise<boolean>
}

let session: SessionHooks | null = null

export function bindSession(hooks: SessionHooks | null): void {
  session = hooks
}

function isAuthRoute(request: Request): boolean {
  return request.url.startsWith(new URL(`${API_BASE_URL}/auth/`, window.location.href).href)
}

function withToken(request: Request): Request {
  const token = session?.accessToken()
  if (!token) {
    return request
  }
  const authorised = new Request(request)
  authorised.headers.set('Authorization', `Bearer ${token}`)
  return authorised
}

/**
 * ARCHITECTURE §7.1: an expired access token gets one refresh and one retry.
 * `/auth/*` calls are never retried: a 401 there is the answer itself.
 */
export async function sessionFetch(request: Request): Promise<Response> {
  const retry = request.clone()
  const response = await fetch(withToken(request))
  if (response.status !== 401 || !session || isAuthRoute(request)) {
    return response
  }
  return (await session.refresh()) ? fetch(withToken(retry)) : response
}

export const api = createClient<paths>({ baseUrl: API_BASE_URL, fetch: sessionFetch })
