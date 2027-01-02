import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('an asset is depreciated, and a euro invoice is revalued and paid at another rate', async ({
  page,
}) => {
  await register(page, 'Playwright Assets')
  const menu = page.getByRole('navigation')

  // A van that cost 12,000 is written off over 24 months: 500 a month.
  await menu.getByRole('link', { name: 'General ledger' }).click()
  await menu.getByRole('link', { name: 'Fixed assets' }).click()
  await page.getByRole('button', { name: 'New asset' }).click()
  const asset = page.getByRole('dialog')
  await asset.getByLabel('Code').fill('VAN')
  await asset.getByLabel('Name').fill('Delivery van')
  await asset.getByLabel('Cost').fill('12000')
  await asset.getByLabel('Useful life in months').fill('24')
  await asset.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'VAN', exact: true })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Depreciation to post' })).toContainText('500.00')
  await page.getByRole('button', { name: 'Post depreciation' }).click()
  await expect(page.getByRole('table', { name: 'Depreciation runs' })).toContainText('DEP-0001')
  await expect(page.getByRole('row', { name: /VAN Delivery van/ })).toContainText('11,500.00')
  await expect(page.getByText('Nothing is left to depreciate up to that month.')).toBeVisible()

  // An invoice for 1,000 euros when the euro is worth 1.10.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Customers' }).click()
  await page.getByRole('button', { name: 'New customer' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('Globex GmbH')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Globex GmbH', exact: true })).toBeVisible()
  await menu.getByRole('link', { name: 'Invoices' }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex GmbH' })
  await page.getByLabel('Currency').selectOption('EUR')
  await page.getByLabel('Exchange rate').fill('1.10')
  await page.getByLabel('Description, line 1').fill('Consulting')
  await page.getByLabel('Unit price, line 1').fill('1000')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()
  await expect(page.getByRole('main')).toContainText('€1,000.00')
  const invoiceUrl = page.url()

  // At the month end the euro is worth 1.25: the receivable is worth 150 more.
  await menu.getByRole('link', { name: 'General ledger' }).click()
  await menu.getByRole('link', { name: 'Currency revaluation' }).click()
  await expect(page.getByLabel('Rate for EUR')).toHaveValue('1.1')
  await page.getByLabel('Rate for EUR').fill('1.25')
  await page.getByRole('button', { name: 'Post revaluation' }).click()
  const revaluation = page.getByRole('row', { name: /REV-0001/ })
  await expect(revaluation).toContainText('150.00')
  await expect(revaluation).toContainText('EUR 1.25')

  // The customer pays in euros. The rate starts from the last one used.
  await page.goto(invoiceUrl)
  await page.getByRole('link', { name: 'Record payment' }).click()
  await expect(page.getByLabel('Currency').locator('option:checked')).toHaveText('EUR')
  await expect(page.getByLabel('Exchange rate')).toHaveValue('1.25')
  await page.getByLabel('Exchange rate').fill('1.20')
  await page.getByRole('button', { name: /Record/ }).click()
  await expect(page.getByRole('heading', { name: /Payment PAY-\d+/ })).toBeVisible()
  await expect(page.getByRole('main')).toContainText('€1,000.00')

  // The 100 gained between 1.10 and 1.20 is in the exchange account.
  await menu.getByRole('link', { name: 'General ledger' }).click()
  await menu.getByRole('link', { name: 'Chart of accounts' }).click()
  await expect(page.getByRole('row', { name: /6950/ })).toContainText('Exchange gains and losses')
})
