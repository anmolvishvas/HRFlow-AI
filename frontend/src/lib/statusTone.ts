/**
 * The single status → tone map (DESIGN §5.2). Badges are domain-mapped, never
 * chosen ad hoc. Add new statuses here as modules introduce them.
 */

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'ai' | 'neutral'

const STATUS_TONES: Readonly<Record<string, Tone>> = {
  // Success
  approved: 'success',
  active: 'success',
  calculated: 'success',
  done: 'success',
  completed: 'success',
  paid: 'success',
  ready: 'success',
  // Warning
  pending: 'warning',
  needs_approval: 'warning',
  waiting: 'warning',
  draft: 'warning',
  on_notice: 'warning',
  notice: 'warning',
  suspended: 'warning',
  exception: 'warning',
  partial: 'warning',
  // Danger
  rejected: 'danger',
  failed: 'danger',
  exited: 'danger',
  overdue: 'danger',
  blocked: 'danger',
  // Info
  full_time: 'info',
  probation: 'info',
  onboarding: 'info',
  // AI
  ai_draft: 'ai',
  agent_draft: 'ai',
  ai_scored: 'ai',
  ai_suggestion: 'ai',
  ai_generated: 'ai',
  // Neutral
  cancelled: 'neutral',
  archived: 'neutral',
  not_started: 'neutral',
  withdrawn: 'neutral',
}

/** Returns the badge tone for a status key; unknown statuses are neutral. */
export function toneForStatus(status: string): Tone {
  return STATUS_TONES[status] ?? 'neutral'
}
