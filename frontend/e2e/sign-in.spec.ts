import { expect, test } from '@playwright/test'

import { signInAsDemo } from './helpers.ts'

test('an owner signs in and sees the dashboard and every section', async ({ page }) => {
  await signInAsDemo(page, 'owner')
  const menu = page.getByRole('navigation')
  for (const section of ['General ledger', 'Sales', 'Purchases', 'Banking', 'Reports']) {
    await expect(menu.getByRole('link', { name: section, exact: true })).toBeVisible()
  }
  await expect(menu.getByRole('link', { name: 'Members' })).toBeVisible()
  await expect(page.getByText('Cash', { exact: true })).toBeVisible()
})

test('a viewer cannot reach the pages that run the organisation', async ({ page }) => {
  await signInAsDemo(page, 'viewer')
  const menu = page.getByRole('navigation')
  await expect(menu.getByRole('link', { name: 'Reports', exact: true })).toBeVisible()
  await expect(menu.getByRole('link', { name: 'Members' })).toHaveCount(0)
  await expect(menu.getByRole('link', { name: 'Roles' })).toHaveCount(0)
  await page.goto('/settings/roles')
  await expect(page.getByText('This page needs the admin role or higher.')).toBeVisible()
})

test('a wrong password is refused', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('owner@demo.example.com')
  await page.getByRole('textbox', { name: 'Password' }).fill('not the password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Incorrect email or password')).toBeVisible()
})

test('the app switches to Arabic and reads right to left', async ({ page }) => {
  await signInAsDemo(page, 'owner')
  await page.getByRole('button', { name: 'Language' }).click()
  await page.getByRole('menuitem', { name: 'العربية' }).click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByRole('navigation').getByRole('link', { name: 'دفتر الأستاذ العام' })).toBeVisible()
  // The choice is remembered across a reload.
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
  await page.getByRole('button', { name: 'اللغة' }).click()
  await page.getByRole('menuitem', { name: 'English' }).click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
})
