import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('an item fills a quotation, the quotation becomes an invoice, and an expense is recorded', async ({
  page,
}) => {
  await register(page, 'Playwright Everyday')
  const menu = page.getByRole('navigation')

  // A service with its usual price and income account.
  await menu.getByRole('link', { name: 'Products and services' }).click()
  await page.getByRole('button', { name: 'New item' }).click()
  const item = page.getByRole('dialog')
  await item.getByLabel('Code').fill('CONSULT')
  await item.getByLabel('Name').fill('Consulting')
  await item.getByLabel(/^Sale price/).fill('150')
  await item.getByLabel('Income account').selectOption({ label: '4000 Sales' })
  await item.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'CONSULT', exact: true })).toBeVisible()

  // A customer to quote.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Customers' }).click()
  await page.getByRole('button', { name: 'New customer' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('Globex Ltd')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Globex Ltd', exact: true })).toBeVisible()

  // Choosing the item fills the line in.
  await menu.getByRole('link', { name: 'Quotations' }).click()
  await page.getByRole('link', { name: 'New quotation' }).click()
  await page.getByLabel('Customer').selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'CONSULT Consulting' })
  await expect(page.getByLabel('Description, line 1')).toHaveValue('Consulting')
  await expect(page.getByLabel('Unit price, line 1')).toHaveValue('150.00')
  await page.getByLabel('Quantity, line 1').fill('4')
  await expect(page.getByRole('status')).toContainText('600.00')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByRole('heading', { name: 'Draft quotation' })).toBeVisible()

  // Sent, then turned into a draft invoice with the same line.
  await page.getByRole('button', { name: 'Mark as sent' }).click()
  await expect(page.getByRole('heading', { name: /Quotation QUO-\d+/ })).toBeVisible()
  await page.getByRole('button', { name: 'Turn into an invoice' }).click()
  await expect(page.getByLabel('Description, line 1')).toHaveValue('Consulting')
  await expect(page.getByLabel('Reference')).toHaveValue(/^QUO-\d+$/)
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()
  await expect(page.getByText('unpaid', { exact: true })).toBeVisible()

  // A taxi, paid from the bank.
  await menu.getByRole('link', { name: 'Purchases', exact: true }).click()
  await menu.getByRole('link', { name: 'Expenses' }).click()
  await page.getByRole('link', { name: 'New expense' }).click()
  await page.getByLabel('Their name').fill('City Taxi')
  await page.getByLabel('Description, line 1').fill('Taxi to the airport')
  await page.getByLabel('Account, line 1').selectOption({ label: '6900 Other expenses' })
  await page.getByLabel('Amount, line 1').fill('60')
  await page.getByRole('button', { name: 'Record expense' }).click()
  await expect(page.getByRole('heading', { name: /Expense EXP-\d+/ })).toBeVisible()
  await expect(page.getByText(/to City Taxi/)).toBeVisible()

  // The item shows in the sales report.
  await menu.getByRole('link', { name: 'Reports', exact: true }).click()
  await menu.getByRole('link', { name: 'Sales by item' }).click()
  await expect(page.getByRole('row', { name: /CONSULT/ })).toContainText('600.00')
})
