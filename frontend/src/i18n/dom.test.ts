import { afterEach, expect, test } from 'vitest'

import { makeTranslator, translateDocument } from './dom.ts'

const translator = makeTranslator({
  Save: 'حفظ',
  invoice: 'فاتورة',
  'Edit {0}': 'تعديل {0}',
  'Edit draft {0}': 'تعديل مسودة {0}',
  'Line {0} of {1}': 'السطر {0} من {1}',
  'Enter a name': 'أدخل اسمًا',
  'Rate (%)': 'النسبة (%)',
})

afterEach(() => {
  translateDocument(null)
  document.body.innerHTML = ''
})

/** Mutation observers report after the current task. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

test('a whole string is translated, and the spaces around it are kept', () => {
  expect(translator.translate('Save')).toBe('حفظ')
  expect(translator.translate('  Save\n ')).toBe('  حفظ\n ')
  expect(translator.translate('Rate (%)')).toBe('النسبة (%)')
  expect(translator.translate('Saved')).toBeNull()
  expect(translator.translate('   ')).toBeNull()
})

test('a pattern carries its values across, translating the ones it knows', () => {
  expect(translator.translate('Edit Consulting')).toBe('تعديل Consulting')
  expect(translator.translate('Edit draft invoice')).toBe('تعديل مسودة فاتورة')
  expect(translator.translate('Line 2 of 5')).toBe('السطر 2 من 5')
})

test('the page is translated, follows changes, and goes back to English', async () => {
  document.body.innerHTML =
    '<button>Save</button><input placeholder="Enter a name" value="Save"><p>Unknown words</p>'
  const button = document.querySelector('button') as HTMLButtonElement
  const input = document.querySelector('input') as HTMLInputElement
  translateDocument(translator)
  expect(button.textContent).toBe('حفظ')
  expect(input.placeholder).toBe('أدخل اسمًا')
  // What a person typed is theirs, and text with no translation is left alone.
  expect(input.value).toBe('Save')
  expect(document.querySelector('p')?.textContent).toBe('Unknown words')

  // New content, and a change to what is there, are translated as they arrive.
  const added = document.createElement('span')
  added.textContent = 'Edit Chairs'
  document.body.append(added)
  ;(button.firstChild as Text).data = 'Edit draft invoice'
  input.setAttribute('aria-label', 'Save')
  await settle()
  expect(added.textContent).toBe('تعديل Chairs')
  expect(button.textContent).toBe('تعديل مسودة فاتورة')
  expect(input.getAttribute('aria-label')).toBe('حفظ')

  translateDocument(null)
  expect(button.textContent).toBe('Edit draft invoice')
  expect(added.textContent).toBe('Edit Chairs')
  expect(input.placeholder).toBe('Enter a name')
  expect(input.getAttribute('aria-label')).toBe('Save')
})

test('text marked as not for translation is left as it is', () => {
  document.body.innerHTML = '<p translate="no"><span>Save</span></p><pre>Save</pre>'
  translateDocument(translator)
  expect(document.body.textContent).toBe('SaveSave')
})
