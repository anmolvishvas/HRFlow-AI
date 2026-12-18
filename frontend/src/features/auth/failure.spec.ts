import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/client'

import { describeFailure, describeSignInFailure } from './failure'

const error = (status: number) =>
  new ApiError(status, { type: 'x', title: 'x', status, request_id: 'req-42' })

describe('describeFailure', () => {
  it('says an expired session stopped the save, without a request ID', () => {
    expect(describeFailure(error(401))).toEqual({
      message: 'Your session expired before this was saved. Sign in again, then try again.',
      requestId: null,
    })
  })

  it('keeps the request ID only for unexpected failures', () => {
    expect(describeFailure(error(429)).requestId).toBeNull()
    expect(describeFailure(error(500)).requestId).toBe('req-42')
  })
})

describe('describeSignInFailure', () => {
  it('gives one message for any wrong email or password', () => {
    expect(describeSignInFailure(error(401)).message).toBe('Email or password is incorrect.')
  })
})
