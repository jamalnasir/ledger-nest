import { expect, test } from '@playwright/test'

import { register } from './helpers.ts'

test('a bill puts stock in, an invoice takes it out at cost, and an adjustment corrects it', async ({
  page,
}) => {
  await register(page, 'Playwright Inventory')
  const menu = page.getByRole('navigation')
  const party = async (button: string, name: string) => {
    await page.getByRole('button', { name: button }).click()
    await page.getByRole('dialog').getByLabel('Name').fill(name)
    await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('cell', { name, exact: true })).toBeVisible()
  }
  const stockRow = async () => {
    await menu.getByRole('link', { name: 'Inventory', exact: true }).click()
    return page.getByRole('row', { name: /WIDGET/ })
  }

  // A product whose stock is tracked.
  await menu.getByRole('link', { name: 'Products and services' }).click()
  await page.getByRole('button', { name: 'New item' }).click()
  const item = page.getByRole('dialog')
  await item.getByLabel('Code').fill('WIDGET')
  await item.getByLabel('Name').fill('Widget')
  await item.getByLabel('Kind').selectOption({ label: 'Product' })
  await item.getByRole('checkbox', { name: 'Track stock' }).check()
  await item.getByLabel(/^Sale price/).fill('50')
  await item.getByLabel('Income account').selectOption({ label: '4000 Sales' })
  await item.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'WIDGET', exact: true })).toBeVisible()

  // Ten are bought at 10 each. The line goes to the inventory account by itself.
  await menu.getByRole('link', { name: 'Purchases', exact: true }).click()
  await menu.getByRole('link', { name: 'Vendors' }).click()
  await party('New vendor', 'Supply Co')
  await menu.getByRole('link', { name: 'Bills' }).click()
  await page.getByRole('link', { name: 'New bill' }).click()
  await page.getByLabel('Vendor', { exact: true }).selectOption({ label: 'Supply Co' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await expect(page.getByLabel('Account, line 1').locator('option:checked')).toHaveText(
    '1200 Inventory',
  )
  await page.getByLabel('Quantity, line 1').fill('10')
  await page.getByLabel('Unit price, line 1').fill('10')
  await page.getByRole('button', { name: 'Post bill' }).click()
  await expect(page.getByRole('heading', { name: /Bill BILL-\d+/ })).toBeVisible()

  let row = await stockRow()
  await expect(row).toContainText('10')
  await expect(row).toContainText('100.00')

  // Four are sold. They leave stock at what they cost.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await menu.getByRole('link', { name: 'Customers' }).click()
  await party('New customer', 'Globex Ltd')
  await menu.getByRole('link', { name: 'Invoices' }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await page.getByLabel('Quantity, line 1').fill('4')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()

  row = await stockRow()
  await expect(row).toContainText('60.00')

  // The history of the item names both documents.
  await row.getByRole('link', { name: 'WIDGET' }).click()
  await expect(page.getByRole('link', { name: /Invoice INV-\d+/ })).toBeVisible()
  await expect(page.getByRole('link', { name: /Bill BILL-\d+/ })).toBeVisible()

  // One is found damaged.
  await menu.getByRole('link', { name: 'Stock adjustments' }).click()
  await page.getByRole('link', { name: 'New adjustment' }).click()
  await page.getByLabel('Against account').selectOption({ label: '6900 Other expenses' })
  await page.getByLabel('Reason').fill('Damaged')
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await page.getByLabel('Change, line 1').fill('-1')
  await page.getByRole('button', { name: 'Record adjustment' }).click()
  await expect(page.getByRole('heading', { name: /Stock adjustment ADJ-\d+/ })).toBeVisible()

  row = await stockRow()
  await expect(row).toContainText('50.00')

  // More than there is cannot be sold.
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await page.getByLabel('Quantity, line 1').fill('100')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByText(/has 5 of WIDGET Widget, and 100 is needed/)).toBeVisible()

  // A second warehouse, and two widgets moved to it.
  await menu.getByRole('link', { name: 'Inventory', exact: true }).click()
  await menu.getByRole('link', { name: 'Warehouses and settings' }).click()
  await expect(page.getByRole('cell', { name: 'MAIN', exact: true })).toBeVisible()
  await expect(page.getByLabel('Costing method')).toBeDisabled()
  await page.getByRole('button', { name: 'New warehouse' }).click()
  const warehouse = page.getByRole('dialog')
  await warehouse.getByLabel('Code').fill('SHOP')
  await warehouse.getByLabel('Name').fill('Shop floor')
  await warehouse.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('cell', { name: 'SHOP', exact: true })).toBeVisible()

  await menu.getByRole('link', { name: 'Stock transfers' }).click()
  await page.getByRole('link', { name: 'New transfer' }).click()
  await page.getByLabel('To', { exact: true }).selectOption({ label: 'Shop floor' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await page.getByLabel('Quantity, line 1').fill('2')
  await page.getByRole('button', { name: 'Record transfer' }).click()
  await expect(page.getByRole('heading', { name: /Stock transfer TRF-\d+/ })).toBeVisible()
  await expect(page.getByText('from Main warehouse to Shop floor')).toBeVisible()

  // With two warehouses, an invoice line for a stock item says where it is taken from.
  await menu.getByRole('link', { name: 'Stock on hand' }).click()
  await page.getByLabel('Warehouse').selectOption({ label: 'Shop floor' })
  await expect(page.getByRole('row', { name: /WIDGET/ })).toContainText('20.00')
  await menu.getByRole('link', { name: 'Sales', exact: true }).click()
  await page.getByRole('link', { name: 'New invoice' }).click()
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Globex Ltd' })
  await page.getByLabel('Item, line 1').selectOption({ label: 'WIDGET Widget' })
  await page.getByLabel('Warehouse, line 1').selectOption({ label: 'Shop floor' })
  await page.getByLabel('Quantity, line 1').fill('3')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByText(/Shop floor has 2 of WIDGET Widget, and 3 is needed/)).toBeVisible()
  await page.getByLabel('Quantity, line 1').fill('2')
  await page.getByRole('button', { name: 'Post invoice' }).click()
  await expect(page.getByRole('heading', { name: /Invoice INV-\d+/ })).toBeVisible()
})
