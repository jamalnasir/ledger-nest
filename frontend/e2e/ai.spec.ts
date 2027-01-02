import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

// The stack runs with AI_PROVIDER=fake: a stand-in that calls nobody and reads a "PDF"
// that is JSON as exactly what it says.
const bill = {
  document_type: 'bill',
  vendor_name: 'Paper Mill Ltd',
  vendor_tax_number: null,
  document_number: 'PM-204',
  document_date: '2027-01-02',
  due_date: null,
  currency: 'USD',
  prices_include_tax: false,
  paid: false,
  lines: [
    {
      description: 'Printer paper',
      quantity: '10',
      unit_price: '4.50',
      account_code: '6300',
      tax_rate_id: null,
      tax_percent: null,
    },
  ],
  subtotal: '45.00',
  tax_total: '0',
  total: '45.00',
  notes: null,
}

test('an admin allows AI, a bill is read, and it opens as a draft to check', async ({ page }) => {
  await register(page, 'Playwright AI')
  const menu = page.getByRole('navigation')

  // Off until an admin allows it.
  await menu.getByRole('link', { name: 'Purchases', exact: true }).click()
  await menu.getByRole('link', { name: 'Read a document' }).click()
  await expect(page.getByText('AI is not on for this company')).toBeVisible()

  await menu.getByRole('link', { name: 'AI', exact: true }).click()
  await expect(page.getByText(/Provided by this server/)).toBeVisible()
  // The providers a company can connect with its own key.
  await expect(page.getByLabel('Provider').locator('option')).toHaveText([
    'Claude (Anthropic)',
    'OpenAI',
    'Gemini (Google)',
    'DeepSeek',
  ])
  // The switch turns once the server has saved the choice.
  const allow = page.getByRole('switch', { name: /Allow AI features/ })
  await allow.click()
  await expect(allow).toBeChecked()
  await page.getByRole('button', { name: 'Test the connection' }).click()
  await expect(page.getByText(/It works/)).toBeVisible()

  // The vendor is on file, so the document is matched to it.
  await menu.getByRole('link', { name: 'Purchases', exact: true }).click()
  await menu.getByRole('link', { name: 'Vendors' }).click()
  await page.getByRole('button', { name: 'New vendor' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('Paper Mill Ltd')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Paper Mill Ltd', exact: true })).toBeVisible()

  await menu.getByRole('link', { name: 'Read a document' }).click()
  await page.locator('input[type="file"]').setInputFiles({
    name: 'paper-mill.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from(JSON.stringify(bill)),
  })
  await page.getByRole('button', { name: 'Read it' }).click()
  await expect(page.getByText(/Paper Mill Ltd · PM-204/)).toBeVisible()
  await expect(page.getByText('Check before you save')).toHaveCount(0)
  await expect(page.getByRole('table', { name: 'What was read' })).toContainText('6300 Office supplies')

  // Nothing is saved: the proposal opens in the usual form.
  await page.getByRole('button', { name: 'Open as a draft bill' }).click()
  await expect(page.getByLabel('Vendor', { exact: true }).locator('option:checked')).toHaveText(
    'Paper Mill Ltd',
  )
  await expect(page.getByLabel('Description, line 1')).toHaveValue('Printer paper')
  await expect(page.getByLabel('Unit price, line 1')).toHaveValue('4.50')
  await expect(page.getByLabel('Vendor reference')).toHaveValue('PM-204')

  // The call is on record.
  await menu.getByRole('link', { name: 'AI', exact: true }).click()
  await expect(page.getByRole('row', { name: /paper-mill\.pdf/ })).toContainText('Read a document')
})
