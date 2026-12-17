/** Form-level messages for the sign-in pages' unexpected failures (DESIGN §9.3). */
import { ApiError } from '@/api/client'

export interface Failure {
  message: string
  requestId: string | null
}

export const CHECK_FIELDS: Failure = { message: 'Check the highlighted fields.', requestId: null }

/** 429 (API §8) or anything unexpected; the request ID helps support find it. */
export function describeFailure(error: unknown): Failure {
  if (error instanceof ApiError && error.status === 429) {
    return { message: 'Too many attempts. Wait a few minutes, then try again.', requestId: null }
  }
  return {
    message: 'Something went wrong on our side. Try again in a moment.',
    requestId: error instanceof ApiError ? error.requestId : null,
  }
}

/** API-13: a used, expired or unknown link is a 422 on the `token` field. */
export function isInvalidLink(error: unknown): boolean {
  return error instanceof ApiError && error.status === 422 && 'token' in error.fieldErrors()
}
