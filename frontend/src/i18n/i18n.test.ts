import { afterEach, expect, test } from 'vitest'

import { navigation, settingsNavigation } from '../routes/navigation.ts'
import { ar } from './ar.ts'
import i18n, { directionOf, setLanguage } from './index.ts'

afterEach(() => setLanguage('en'))

test('English is the key, Arabic is looked up', async () => {
  expect(i18n.t('Dashboard')).toBe('Dashboard')
  expect(i18n.t('Welcome to {{name}}', { name: 'Acme' })).toBe('Welcome to Acme')
  await setLanguage('ar')
  expect(i18n.t('Dashboard')).toBe('لوحة المعلومات')
  expect(i18n.t('Welcome to {{name}}', { name: 'Acme' })).toBe('مرحبًا بك في Acme')
  expect(i18n.t('In {{count}} bank account', { count: 2 })).toBe('في حسابين بنكيين')
  // Not translated yet: shown in English.
  expect(i18n.t('Post and administer')).toBe('Post and administer')
})

test('Arabic reads right to left, and the page follows', async () => {
  expect(directionOf('ar')).toBe('rtl')
  await setLanguage('ar')
  expect(document.documentElement.dir).toBe('rtl')
  expect(document.documentElement.lang).toBe('ar')
  await setLanguage('en')
  expect(document.documentElement.dir).toBe('ltr')
})

test('every menu label has an Arabic translation', () => {
  const labels = [...navigation, ...settingsNavigation].flatMap((item) => [
    item.label,
    ...(item.children ?? []).map((child) => child.label),
  ])
  expect(labels.filter((label) => !(label in ar))).toEqual([])
})
