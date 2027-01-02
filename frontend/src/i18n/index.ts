import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import { ar } from './ar.ts'
import { makeTranslator, translateDocument } from './dom.ts'

export const LANGUAGES = [
  { code: 'en', name: 'English', direction: 'ltr' },
  { code: 'ar', name: 'العربية', direction: 'rtl' },
] as const
export type LanguageCode = (typeof LANGUAGES)[number]['code']

const STORAGE_KEY = 'ledgernest.language'

function remembered(): LanguageCode {
  const stored = localStorage.getItem(STORAGE_KEY)
  return LANGUAGES.some((language) => language.code === stored) ? (stored as LanguageCode) : 'en'
}

export function directionOf(code: string): 'ltr' | 'rtl' {
  return LANGUAGES.find((language) => language.code === code)?.direction ?? 'ltr'
}

/** Sets the page's language and reading direction. */
function applyToDocument(code: string): void {
  document.documentElement.lang = code
  document.documentElement.dir = directionOf(code)
}

// The English text is the key, so English needs no file and a phrase that is not
// translated yet falls back to English on its own.
void i18n.use(initReactI18next).init({
  lng: remembered(),
  fallbackLng: 'en',
  resources: {
    en: {
      translation: {
        'In {{count}} bank account_one': 'In {{count}} bank account',
        'In {{count}} bank account_other': 'In {{count}} bank accounts',
      },
    },
    ar: { translation: ar },
  },
  keySeparator: false,
  nsSeparator: false,
  interpolation: { escapeValue: false },
})
applyToDocument(i18n.language)

/**
 * Most screens are plain English with no translation calls. For Arabic, the document
 * itself is translated from a dictionary of every screen's text, which is loaded only
 * when Arabic is chosen.
 */
async function translateScreens(code: string): Promise<void> {
  if (code !== 'ar') {
    translateDocument(null)
    return
  }
  const screens = (await import('./ar-screens.json')).default as Record<string, string>
  // The language may have changed again while the dictionary was loading.
  if (i18n.language === 'ar') translateDocument(makeTranslator({ ...screens, ...ar }))
}
void translateScreens(i18n.language)

export async function setLanguage(code: LanguageCode): Promise<void> {
  localStorage.setItem(STORAGE_KEY, code)
  applyToDocument(code)
  await i18n.changeLanguage(code)
  await translateScreens(code)
}

export default i18n
