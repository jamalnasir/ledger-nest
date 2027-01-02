import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('a new organisation sets up a branch, tags an entry and reads its profit and loss', async ({
  page,
}) => {
  await register(page, 'Playwright Trading')
  const menu = page.getByRole('navigation')

  // A branch to tag entries with.
  await menu.getByRole('link', { name: 'General ledger', exact: true }).click()
  await menu.getByRole('link', { name: 'Branches and departments' }).click()
  await page.getByRole('button', { name: 'New branch' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Code').fill('DXB')
  await dialog.getByLabel('Name').fill('Dubai')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Dubai', exact: true })).toBeVisible()

  // A cash sale, tagged with the branch and posted.
  await menu.getByRole('link', { name: 'Journal entries' }).click()
  await page.getByRole('link', { name: 'New entry' }).click()
  await page.getByLabel('Description').fill('Cash sale')
  await page.getByLabel('Account, line 1').selectOption({ label: '1010 Bank account' })
  await page.getByLabel('Branch, line 1').selectOption({ label: 'Dubai' })
  await page.getByLabel('Debit, line 1').fill('1200')
  await page.getByLabel('Account, line 2').selectOption({ label: '4000 Sales' })
  await page.getByLabel('Branch, line 2').selectOption({ label: 'Dubai' })
  await page.getByLabel('Credit, line 2').fill('1200')
  await page.getByRole('button', { name: 'Post', exact: true }).click()
  await expect(page.getByText('posted', { exact: true })).toBeVisible()

  // Profit and loss for the branch shows the sale.
  await menu.getByRole('link', { name: 'Reports', exact: true }).click()
  await menu.getByRole('link', { name: 'Profit and loss' }).click()
  await page.getByLabel('Branch').selectOption({ label: 'Dubai' })
  await expect(page.getByRole('row', { name: /Total income/ })).toContainText('1,200.00')
})

test('an owner makes a role that sees sales only', async ({ page }) => {
  await register(page, 'Playwright Roles')
  await page.getByRole('navigation').getByRole('link', { name: 'Roles' }).click()
  await page.getByRole('button', { name: 'New role' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('Sales desk')
  await dialog.getByLabel('General ledger').selectOption('none')
  await dialog.getByLabel('Sales').selectOption('post')
  await dialog.getByLabel('Posting limit').fill('5000')
  await dialog.getByRole('button', { name: 'Save' }).click()
  const row = page.getByRole('row', { name: /Sales desk/ })
  await expect(row).toContainText('No access')
  await expect(row).toContainText('Post')
})

test('document numbers and opening balances are set up', async ({ page }) => {
  await register(page, 'Playwright Setup')
  const menu = page.getByRole('navigation')

  // Invoices become SI-000100, SI-000101, ...
  await menu.getByRole('link', { name: 'Document numbers' }).click()
  await page.getByLabel('Prefix for invoices').fill('SI')
  await page.getByLabel('Digits for invoices').fill('6')
  await page.getByLabel('Next number for invoices').fill('100')
  await expect(page.getByRole('row', { name: /Invoices/ })).toContainText('SI-000100')
  await page.getByRole('button', { name: 'Save numbering' }).click()
  await expect(page.getByRole('button', { name: 'Save numbering' })).toBeDisabled()

  // What the bank held on the first day; the rest goes to Opening balance equity.
  await menu.getByRole('link', { name: 'General ledger', exact: true }).click()
  await menu.getByRole('link', { name: 'Opening balances' }).click()
  await page.getByLabel('Balance of Bank account').fill('25000')
  await expect(page.getByText(/25,000\.00 goes to Opening balance equity as a credit/)).toBeVisible()
  await page.getByRole('button', { name: 'Post opening balances' }).click()
  await expect(page.getByText('Opening balances are entered')).toBeVisible()

  await menu.getByRole('link', { name: 'Reports', exact: true }).click()
  await menu.getByRole('link', { name: 'Balance sheet' }).click()
  await expect(page.getByRole('row', { name: /Opening balance equity/ })).toContainText('25,000.00')
})

test('two-factor sign-in can be started from the security page', async ({ page }) => {
  await register(page, 'Playwright Security')
  await page.getByRole('button', { name: /^Account:/ }).click()
  await page.getByRole('menuitem', { name: 'Security' }).click()
  await expect(page.getByRole('heading', { name: 'Two-factor sign-in' })).toBeVisible()
  // This browser is the only place the new account is signed in.
  await expect(page.getByText('This one')).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Account created' })).toBeVisible()
  // The button waits for the password.
  await expect(page.getByRole('button', { name: 'Set up two-factor sign-in' })).toBeDisabled()
})
