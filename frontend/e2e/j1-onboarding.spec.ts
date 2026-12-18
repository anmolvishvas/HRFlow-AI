/**
 * Journey J1 (PRD §6), Phase 3 part: the Super Admin creates a tenant and its
 * first Org Admin accepts the invite, signs in and acknowledges the privacy notice.
 * Org settings, departments and designations join this journey in Phase 4.
 *
 * Runs against the real stack from `make e2e`: a fresh database with only the
 * bootstrap Super Admin, the worker sending email to Mailpit, and no mocks.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const MAILPIT = process.env.E2E_MAILPIT_URL ?? 'http://localhost:8025'
const SUPER_ADMIN = process.env.E2E_SUPERADMIN_EMAIL ?? 'e2e.operator@example.test'
const BOOTSTRAP_PASSWORD = process.env.E2E_SUPERADMIN_PASSWORD ?? 'e2e-only-temporary-pass'
const SUPER_ADMIN_PASSWORD = 'granite-harbour-violet'
const ORG_ADMIN = 'people.lead@northwind.example.test'
const ORG_ADMIN_PASSWORD = 'cedar-lantern-orbit'

/** WCAG 2.1 AA (PRD NFR-UX-02, DESIGN §12): no axe violations on any page of the journey. */
async function expectAccessible(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([])
}

async function signIn(page: Page, email: string, password: string): Promise<void> {
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

function mailSearch(to: string): string {
  return `${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${to}"`)}`
}

/** The invite link from the newest email to `to`; the worker sends it within seconds. */
async function inviteLink(request: APIRequestContext, to: string): Promise<string> {
  let link = ''
  await expect
    .poll(
      async () => {
        const found = (await (await request.get(mailSearch(to))).json()) as {
          messages: { ID: string }[]
        }
        const newest = found.messages.at(0)
        if (!newest) return ''
        const message = (await (
          await request.get(`${MAILPIT}/api/v1/message/${newest.ID}`)
        ).json()) as { Text: string }
        link = /https?:\/\/\S+\/accept-invite#token=[\w-]+/.exec(message.Text)?.[0] ?? ''
        return link
      },
      { timeout: 30_000 },
    )
    .not.toBe('')
  return link
}

test('J1: Super Admin creates a tenant and its Org Admin gets started', async ({
  page,
  browser,
  request,
}) => {
  // Mailpit is shared with the dev stack: drop earlier invites to the same address.
  await request.delete(mailSearch(ORG_ADMIN))

  await test.step('Super Admin replaces the temporary password', async () => {
    await page.goto('/login')
    await expectAccessible(page)
    await signIn(page, SUPER_ADMIN, BOOTSTRAP_PASSWORD)
    await expect(
      page.getByRole('heading', { name: 'Replace your temporary password' }),
    ).toBeVisible()
    await expectAccessible(page)
    await page.getByLabel('Current password').fill(BOOTSTRAP_PASSWORD)
    await page.getByLabel('New password', { exact: true }).fill(SUPER_ADMIN_PASSWORD)
    await page.getByLabel('Confirm new password').fill(SUPER_ADMIN_PASSWORD)
    await page.getByRole('button', { name: 'Change password' }).click()
    // The change ends every session, so the Super Admin signs in again.
    await signIn(page, SUPER_ADMIN, SUPER_ADMIN_PASSWORD)
    await expect(page.getByRole('heading', { name: 'HRFlow AI', exact: true })).toBeVisible()
  })

  await test.step('Super Admin creates the tenant', async () => {
    await page.getByRole('link', { name: 'Tenants', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Tenants', exact: true })).toBeVisible()
    await expect(page.getByText('No tenants yet')).toBeVisible()
    await expectAccessible(page)

    await page.getByRole('button', { name: 'Create tenant' }).first().click()
    const dialog = page.getByRole('dialog', { name: 'Create tenant' })
    await expect(dialog).toBeVisible()
    await expectAccessible(page)
    await dialog.getByLabel('Organisation name').fill('Northwind Labs')
    await dialog.getByLabel('Slug').fill('northwind-labs')
    await dialog.getByLabel("First Org Admin's email").fill(ORG_ADMIN)
    await dialog.getByRole('button', { name: 'Create tenant' }).click()

    await expect(
      page.getByText(`Northwind Labs was created. An invite was sent to ${ORG_ADMIN}.`),
    ).toBeVisible()
    await expect(page.getByRole('row', { name: /Northwind Labs/ })).toContainText('Active')
    await expectAccessible(page)
  })

  // The Org Admin is another person: a separate browser context with no session.
  const orgAdmin = await (await browser.newContext()).newPage()

  await test.step('Org Admin accepts the invite from the email', async () => {
    await orgAdmin.goto(await inviteLink(request, ORG_ADMIN))
    await expect(orgAdmin.getByRole('heading', { name: 'Set up your account' })).toBeVisible()
    await expect(orgAdmin.getByText('You have been invited to Northwind Labs')).toBeVisible()
    await expectAccessible(orgAdmin)
    await orgAdmin.getByLabel('Password', { exact: true }).fill(ORG_ADMIN_PASSWORD)
    await orgAdmin.getByLabel('Confirm password').fill(ORG_ADMIN_PASSWORD)
    await orgAdmin.getByRole('button', { name: 'Create account' }).click()
    await expect(orgAdmin.getByText('Your account is ready. You can now sign in.')).toBeVisible()
    await expectAccessible(orgAdmin)
  })

  await test.step('Org Admin signs in and acknowledges the privacy notice', async () => {
    await orgAdmin.getByRole('link', { name: 'Sign in' }).click()
    await signIn(orgAdmin, ORG_ADMIN, ORG_ADMIN_PASSWORD)
    // FR-CMP-01: the notice must be acknowledged before anything else.
    await expect(orgAdmin.getByRole('heading', { name: 'Privacy notice' })).toBeVisible()
    await expectAccessible(orgAdmin)
    await orgAdmin.getByRole('button', { name: 'Acknowledge and continue' }).click()
    await expect(orgAdmin.getByRole('heading', { name: 'HRFlow AI', exact: true })).toBeVisible()
    await expectAccessible(orgAdmin)
    // The platform console stays with the Super Admin.
    await expect(orgAdmin.getByRole('link', { name: 'Tenants', exact: true })).toHaveCount(0)
  })
})
