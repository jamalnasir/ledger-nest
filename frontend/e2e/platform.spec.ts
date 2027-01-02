import { expect, test } from '@playwright/test'

import { signInAsDemo } from './helpers.ts'

// The demo owner is made a platform admin from the command line before these run:
//   docker compose exec api python -m app.platform.cli grant owner@demo.example.com

test('a member sees the plan and how much of it is used', async ({ page }) => {
  await signInAsDemo(page, 'viewer')
  await page.getByRole('navigation').getByRole('link', { name: 'Plan and usage' }).click()
  await expect(page.getByText(/is on the Standard plan/)).toBeVisible()
  await expect(page.getByRole('main').getByText('Companies', { exact: true })).toBeVisible()
  // The platform area is for the people who run the service.
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Platform' })).toHaveCount(0)
  await page.goto('/platform')
  await expect(page.getByText('This page does not exist.')).toBeVisible()
})

test('a platform admin adds a plan and finds an organisation', async ({ page }) => {
  await signInAsDemo(page, 'owner')
  await page.getByRole('navigation').getByRole('link', { name: 'Platform' }).click()
  await expect(page.getByRole('heading', { name: 'Organisations' })).toBeVisible()

  const code = `starter-${Date.now()}`
  await page.getByRole('button', { name: 'New plan' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Code').fill(code)
  await dialog.getByLabel('Name').fill(`Starter ${code.slice(-5)}`)
  await dialog.getByLabel('Companies').fill('1')
  await dialog.getByLabel('Members').fill('3')
  await dialog.getByRole('button', { name: 'Save' }).click()
  const row = page.getByRole('row', { name: new RegExp(`Starter ${code.slice(-5)}`) })
  await expect(row).toContainText('No limit')
  await expect(row).toContainText('3')

  await page.getByLabel('Search organisations').fill('owner@demo')
  await expect(page.getByRole('row', { name: /Demo Trading Co/ })).toContainText('Standard')
  await page.getByRole('button', { name: 'Manage Demo Trading Co' }).click()
  await expect(page.getByRole('dialog').getByLabel('Plan')).toBeVisible()
})
