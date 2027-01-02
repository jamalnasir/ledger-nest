import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('a company starts from a country, invoices with tax included and reads its tax report', async ({
  page,
}) => {
  await register(page, 'Playwright Tax')
  const menu = page.getByRole('navigation')

  // The United Kingdom's usual rates, as a starting point.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Tax rates and settings' }).click()
  await page.getByRole('button', { name: 'Start from a country' }).click()
  const preset = page.getByRole('dialog')
  await preset.getByLabel('Country').selectOption({ label: 'United Kingdom' })
  await expect(preset.getByText('VAT number')).toBeVisible()
  await preset.getByRole('button', { name: 'Add these rates' }).click()
  await expect(page.getByRole('cell', { name: 'VAT 20%', exact: true })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Reverse charge 20%' })).toBeVisible()

  // A customer to invoice.
  await menu.getByRole('link', { name: 'Customers' }).click()
  await page.getByRole('button', { name: 'New customer' }).click()
  const customer = page.getByRole('dialog')
  await customer.getByLabel('Name').fill('Globex Ltd')
  await customer.getByLabel('Country').fill('gb')
  await customer.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Globex Ltd', exact: true })).toBeVisible()

  // 120.00 with the tax inside it: 100.00 and 20.00.
  await page.goto('/sales/invoices/new')
  await page.getByLabel('Customer').selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Description, line 1').fill('Consulting')
  await page.getByLabel('Unit price, line 1').fill('120')
  await page.getByLabel('Tax, line 1').selectOption({ label: 'VAT 20% (20%)' })
  const totals = page.getByRole('table', { name: 'Invoice totals' })
  await expect(totals).toContainText('144.00')
  await page.getByLabel('Prices include tax').check()
  await expect(totals.getByRole('row', { name: /Subtotal/ })).toContainText('100.00')
  await expect(totals.getByRole('row', { name: /Tax/ })).toContainText('20.00')
  await expect(totals.getByRole('row', { name: /Total/ }).last()).toContainText('120.00')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByText('Unit prices include tax')).toBeVisible()
  await expect(page.getByRole('button', { name: 'E-invoice (XML)' })).toBeVisible()

  // The tax report has the sale and what is owed.
  await menu.getByRole('link', { name: 'Reports', exact: true }).click()
  await menu.getByRole('link', { name: 'Tax report' }).click()
  const row = page.getByRole('row', { name: /VAT 20%/ })
  await expect(row).toContainText('100.00')
  await expect(row).toContainText('20.00')
  await expect(page.getByRole('row', { name: /Net to pay/ })).toContainText('20.00')
})
