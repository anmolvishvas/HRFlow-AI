/** Display labels for employee fields (DESIGN §2.4: sentence case). */
import type { Schemas } from '@/api/client'

type Status = Schemas['EmployeeDirectoryView']['status']
type EmploymentType = Schemas['EmployeeDirectoryView']['employment_type']
type SensitiveField = Schemas['SensitiveField']

export const STATUS_LABELS: Record<Status, string> = {
  onboarding: 'Onboarding',
  active: 'Active',
  notice: 'On notice',
  exited: 'Exited',
}

export const EMPLOYMENT_TYPE_LABELS: Record<EmploymentType, string> = {
  full_time: 'Full time',
  part_time: 'Part time',
  contract: 'Contract',
  intern: 'Intern',
}

/** In the order the profile lists them (DATABASE §5.3). */
export const SENSITIVE_LABELS: Record<SensitiveField, string> = {
  date_of_birth: 'Date of birth',
  gender: 'Gender',
  personal_address: 'Personal address',
  emergency_contact: 'Emergency contact',
  pan: 'PAN',
  uan: 'UAN',
  esi_number: 'ESI number',
  bank_account: 'Bank account',
  bank_ifsc: 'Bank IFSC',
}

export function fullName(employee: { first_name: string; last_name: string | null }): string {
  return [employee.first_name, employee.last_name].filter(Boolean).join(' ')
}
