import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('deferred revenue, the cash forecast, entries to check and the assistant', async ({ page }) => {
  await register(page, 'Playwright Insights')
  const menu = page.getByRole('navigation')

  // A yearly subscription invoiced up front.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Customers' }).click()
  await page.getByRole('button', { name: 'New customer' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('Globex Ltd')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Globex Ltd', exact: true })).toBeVisible()
  await menu.getByRole('link', { name: 'Invoices' }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Description, line 1').fill('Yearly subscription')
  await page.getByLabel('Unit price, line 1').fill('1200')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()

  // Its income is held back and a month of it recognised.
  await menu.getByRole('link', { name: 'Deferred revenue' }).click()
  await page.getByRole('button', { name: 'New schedule' }).click()
  const schedule = page.getByRole('dialog')
  await schedule.getByLabel('Invoice', { exact: true }).selectOption({ index: 1 })
  await schedule.getByLabel('Held back in').selectOption({ label: '2200 Accrued expenses' })
  await expect(schedule.getByLabel('Amount to hold back')).toHaveValue('1200.00')
  await schedule.getByRole('button', { name: 'Hold back and schedule' }).click()
  await expect(page.getByRole('table', { name: 'Revenue schedules' })).toContainText('1,200.00')
  await page.getByRole('button', { name: 'Recognise income' }).click()
  await expect(page.getByRole('status')).toContainText('Recognised $100.00 on 1 schedule.')

  // The forecast expects the invoice to come in.
  await menu.getByRole('link', { name: 'Reports', exact: true }).click()
  await menu.getByRole('link', { name: 'Cash forecast' }).click()
  await expect(page.getByRole('table', { name: 'Cash forecast' })).toContainText('1,200.00')
  await expect(page.getByRole('table', { name: 'How customers pay' })).toContainText('Globex Ltd')
  await menu.getByRole('link', { name: 'Consolidated' }).click()
  await expect(page.getByRole('table', { name: 'Consolidated balances' })).toContainText('1100 Accounts receivable')
  await menu.getByRole('link', { name: 'Entries to check' }).click()
  await expect(page.getByText(/Nothing stands out|What was noticed/).first()).toBeVisible()

  // The assistant needs AI allowed for the company, then answers from the figures.
  await menu.getByRole('link', { name: 'Ask the books' }).click()
  await expect(page.getByText('AI is not switched on')).toBeVisible()
  await menu.getByRole('link', { name: 'AI', exact: true }).click()
  const allow = page.getByRole('switch', { name: /Allow AI features/ })
  await allow.click()
  await expect(allow).toBeChecked()
  await menu.getByRole('link', { name: 'Ask the books' }).click()
  await page.getByLabel('Your question').fill('How are we doing this year?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByLabel('Answer')).toContainText('How are we doing this year?')

  // One screen lists every organisation the person belongs to.
  await menu.getByRole('link', { name: 'My organisations' }).click()
  await expect(page.getByRole('table', { name: 'Organisations' })).toContainText('Playwright Insights')
  await expect(page.getByText('open now')).toBeVisible()
})
