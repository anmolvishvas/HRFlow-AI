/** Form-level messages for the sign-in pages' unexpected failures (DESIGN §9.3). */
import { ApiError } from '@/api/client'

export interface Failure {
  message: string
  requestId: string | null
}

export const CHECK_FIELDS: Failure = { message: 'Check the highlighted fields.', requestId: null }

/**
 * 401 (the session ended; the session-expired dialog asks the user to sign in), 429
 * (API §8) or anything unexpected, where the request ID helps support find it.
 */
export function describeFailure(error: unknown): Failure {
  if (error instanceof ApiError && error.status === 401) {
    return {
      message: 'Your session expired before this was saved. Sign in again, then try again.',
      requestId: null,
    }
  }
  if (error instanceof ApiError && error.status === 429) {
    return { message: 'Too many attempts. Wait a few minutes, then try again.', requestId: null }
  }
  return {
    message: 'Something went wrong on our side. Try again in a moment.',
    requestId: error instanceof ApiError ? error.requestId : null,
  }
}

/** FR-AUTH-01: one message for any wrong email or password, so no account is revealed. */
export function describeSignInFailure(error: unknown): Failure {
  if (error instanceof ApiError && error.status === 401) {
    return { message: 'Email or password is incorrect.', requestId: null }
  }
  if (error instanceof ApiError && error.status === 429) {
    return {
      message: 'Too many sign-in attempts. Wait a few minutes, then try again.',
      requestId: null,
    }
  }
  return {
    message: "We couldn't sign you in right now. Try again in a moment.",
    requestId: error instanceof ApiError ? error.requestId : null,
  }
}

/** API-13: a used, expired or unknown link is a 422 on the `token` field. */
export function isInvalidLink(error: unknown): boolean {
  return error instanceof ApiError && error.status === 422 && 'token' in error.fieldErrors()
}
