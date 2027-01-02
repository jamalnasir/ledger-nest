import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('an approval rule, a reminder rule, and a customer paying from their portal', async ({
  page,
}) => {
  await register(page, 'Playwright Workflows')
  const menu = page.getByRole('navigation')

  // A customer with an email address, and an invoice that is due today.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Customers' }).click()
  await page.getByRole('button', { name: 'New customer' }).click()
  await page.getByRole('dialog').getByLabel('Name').fill('Globex Ltd')
  await page.getByRole('dialog').getByLabel('Email').fill('pay@globex.example')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'Globex Ltd', exact: true })).toBeVisible()
  await menu.getByRole('link', { name: 'Invoices' }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Due date').fill(new Date().toISOString().slice(0, 10))
  await page.getByLabel('Description, line 1').fill('Consulting')
  await page.getByLabel('Unit price, line 1').fill('250')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()

  // A reminder rule, run now, reminds about it.
  await menu.getByRole('link', { name: 'Automation' }).click()
  await page.getByRole('button', { name: 'New rule' }).click()
  const rule = page.getByRole('dialog')
  await rule.getByLabel('Name').fill('Overdue')
  await rule.getByLabel('Days after the due date').fill('0')
  await rule.getByRole('button', { name: 'Save rule' }).click()
  await page.getByRole('button', { name: 'Run Overdue now' }).click()
  await expect(page.getByRole('row', { name: /Overdue/ })).toContainText('Sent 1 reminder.')

  // From now on an invoice of 1,000 or more needs approval.
  await menu.getByRole('link', { name: 'Approvals' }).click()
  await page.getByLabel('Amount for invoice').fill('1000')
  await page.getByLabel('Rule for invoice is on').check()
  await page.getByRole('button', { name: 'Save the rule for invoice' }).click()
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Description, line 1').fill('Big job')
  await page.getByLabel('Unit price, line 1').fill('5000')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByText(/needs approval before it is posted/)).toBeVisible()
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByText('Needs approval before posting')).toBeVisible()
  await page.getByRole('button', { name: 'Ask for approval' }).click()
  await expect(page.getByText('Waiting for approval')).toBeVisible()
  await menu.getByRole('link', { name: 'Approvals' }).click()
  // The person who asked cannot approve their own request.
  await expect(page.getByRole('table', { name: 'Approval requests' })).toContainText('waiting')

  // Online payment through the test provider, and a portal link for the customer.
  await menu.getByRole('link', { name: 'Portals and payment' }).click()
  await page.getByLabel('Money paid online goes into').selectOption({ label: '1010 Bank account' })
  await page.getByLabel('Provider', { exact: true }).selectOption({ label: 'Test provider (takes no money)' })
  await page.getByLabel('Customers can pay online').check()
  await page.getByRole('button', { name: 'Save payment settings' }).click()
  await expect(page.getByRole('status')).toHaveText('Saved.')
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByRole('button', { name: 'Make a link' }).click()
  const address = await page.getByLabel('Portal address').inputValue()
  expect(address).toContain('/portal/')

  // The customer opens the link, with no account, and pays the invoice.
  await page.context().clearCookies()
  await page.goto(new URL(address).pathname)
  await expect(page.getByRole('heading', { name: 'Playwright Workflows' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Documents' })).toContainText('250.00')
  await page.getByRole('button', { name: /^Pay INV-/ }).click()
  await expect(page.getByRole('heading', { name: 'Test payment' })).toBeVisible()
  await page.getByRole('button', { name: 'Pay', exact: true }).click()
  await expect(page.getByRole('table', { name: 'Documents' })).toContainText('paid')
  await expect(page.getByText('Nothing is waiting to be paid.')).toBeVisible()
})
