/**
 * Thin API client (ARCHITECTURE §5, API §2.7). Turns RFC 9457 problem+json
 * responses into a typed ApiError. Generated OpenAPI types replace the
 * hand-written response types once real endpoints exist (AGENTS §6.2).
 */

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

export interface Problem {
  type: string
  title: string
  status: number
  detail?: string
  request_id?: string | null
  errors?: { field: string; code: string; message: string }[]
}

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
}

async function readProblem(response: Response): Promise<Problem | null> {
  if (!response.headers.get('content-type')?.includes('application/problem+json')) {
    return null
  }
  try {
    return (await response.json()) as Problem
  } catch {
    return null
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Accept', 'application/json')
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, method: 'GET', headers })
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response))
  }
  return (await response.json()) as T
}
