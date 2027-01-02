import { expect, type Page } from '@playwright/test'

/** Signs in with one of the demo logins shown on the sign-in page. */
export async function signInAsDemo(page: Page, role: string): Promise<void> {
  await page.goto('/login')
  await page.getByRole('button', { name: new RegExp(`^${role}`, 'i') }).click()
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Dashboard' })).toBeVisible()
}

/** Creates a fresh account with its own organisation, so a test starts from empty books. */
export async function register(page: Page, organisation: string): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`
  await page.goto('/register')
  await page.getByLabel('Your name').fill('Test Person')
  await page.getByLabel('Email').fill(email)
  await page.getByRole('textbox', { name: 'Password' }).fill(`a long passphrase ${Date.now()}`)
  await page.getByLabel('Organisation name').fill(organisation)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: organisation })).toBeVisible()
  return email
}
