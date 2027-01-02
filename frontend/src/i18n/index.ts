import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import { ar } from './ar.ts'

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

export async function setLanguage(code: LanguageCode): Promise<void> {
  localStorage.setItem(STORAGE_KEY, code)
  applyToDocument(code)
  await i18n.changeLanguage(code)
}

export default i18n
