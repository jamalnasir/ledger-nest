/**
 * Translates the page itself. Most screens are written in plain English, with no call
 * to a translation function; this swaps each piece of English text in the document for
 * its Arabic, and keeps doing so as the page changes.
 *
 * English is untouched: with English chosen nothing here runs. The English is kept for
 * every piece that was changed, so switching back puts it all as it was.
 */

/** Attributes that hold text a person reads or a screen reader speaks. */
const ATTRIBUTES = ['placeholder', 'title', 'aria-label', 'alt']
const SKIPPED = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE', 'PRE'])

interface Pattern {
  match: RegExp
  /** The translation, with {0}, {1} where the values go. */
  into: string
}

export interface Translator {
  /** The translation of a whole string, or `null` if there is none. */
  translate: (text: string) => string | null
}

/**
 * Builds a translator from a dictionary whose keys are English. A key with {0}, {1}
 * in it is a pattern: "Edit {0}" translates "Edit Consulting", whatever the value is.
 */
export function makeTranslator(dictionary: Record<string, string>): Translator {
  const exact = new Map<string, string>()
  const patterns: Pattern[] = []
  for (const [english, translated] of Object.entries(dictionary)) {
    if (!/\{\d\}/.test(english)) {
      exact.set(english, translated)
      continue
    }
    const source = english
      .split(/(\{\d\})/)
      .map((part) => (/^\{\d\}$/.test(part) ? '(.+?)' : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))
      .join('')
    patterns.push({ match: new RegExp(`^${source}$`), into: translated })
  }
  // Longer patterns first, so "Invoice {0} to {1}" is tried before "Invoice {0}".
  patterns.sort((a, b) => b.match.source.length - a.match.source.length)
  const seen = new Map<string, string | null>()

  const core = (text: string): string | null => {
    const found = exact.get(text)
    if (found !== undefined) return found
    for (const pattern of patterns) {
      const values = pattern.match.exec(text)
      if (!values) continue
      // A value may itself be a word we know, such as "invoice" in "Edit draft invoice".
      return pattern.into.replace(/\{(\d)\}/g, (_, index: string) => {
        const value = values[Number(index) + 1] ?? ''
        return exact.get(value) ?? value
      })
    }
    return null
  }

  return {
    translate(text) {
      const cached = seen.get(text)
      if (cached !== undefined) return cached
      // Spaces and line breaks around the words are kept as they are.
      const parts = /^(\s*)([\s\S]*?)(\s*)$/.exec(text)
      const words = parts?.[2].replace(/\s+/g, ' ') ?? ''
      const translated = words === '' ? null : core(words)
      const result = translated === null ? null : `${parts?.[1] ?? ''}${translated}${parts?.[3] ?? ''}`
      if (seen.size < 20000) seen.set(text, result)
      return result
    },
  }
}

interface Shown {
  english: string
  translated: string
}

// What each piece of text and each attribute said before it was translated.
const texts = new WeakMap<Text, Shown>()
const attributes = new WeakMap<Element, Map<string, Shown>>()
let observer: MutationObserver | null = null
let active: Translator | null = null

function skip(node: Node): boolean {
  const element = node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement
  return element === null || element.closest('[translate="no"]') !== null || SKIPPED.has(element.tagName)
}

function translateText(node: Text): void {
  if (!active || skip(node)) return
  const before = texts.get(node)
  // Our own change coming back round: nothing to do.
  if (before && node.data === before.translated) return
  const translated = active.translate(node.data)
  if (translated === null || translated === node.data) {
    texts.delete(node)
    return
  }
  texts.set(node, { english: node.data, translated })
  node.data = translated
}

function translateAttributes(element: Element): void {
  if (!active || skip(element)) return
  for (const name of ATTRIBUTES) {
    const value = element.getAttribute(name)
    if (value === null) continue
    const known = attributes.get(element) ?? new Map<string, Shown>()
    if (known.get(name)?.translated === value) continue
    const translated = active.translate(value)
    if (translated === null || translated === value) continue
    known.set(name, { english: value, translated })
    attributes.set(element, known)
    element.setAttribute(name, translated)
  }
}

function walk(root: Node, text: (node: Text) => void, element: (node: Element) => void): void {
  if (root.nodeType === Node.TEXT_NODE) {
    text(root as Text)
    return
  }
  if (root.nodeType !== Node.ELEMENT_NODE) return
  element(root as Element)
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.nodeType === Node.TEXT_NODE) text(node as Text)
    else element(node as Element)
  }
}

function restore(): void {
  walk(
    document.body,
    (node) => {
      const before = texts.get(node)
      if (before && node.data === before.translated) node.data = before.english
      texts.delete(node)
    },
    (node) => {
      for (const [name, before] of attributes.get(node) ?? []) {
        if (node.getAttribute(name) === before.translated) node.setAttribute(name, before.english)
      }
      attributes.delete(node)
    },
  )
}

/**
 * Starts translating the document with `translator`, or with `null` stops and puts the
 * English back. Safe to call again with another translator.
 */
export function translateDocument(translator: Translator | null): void {
  observer?.disconnect()
  observer = null
  if (active) restore()
  active = translator
  if (!translator) return
  walk(document.body, translateText, translateAttributes)
  observer = new MutationObserver((changes) => {
    for (const change of changes) {
      if (change.type === 'characterData') {
        translateText(change.target as Text)
      } else if (change.type === 'attributes') {
        translateAttributes(change.target as Element)
      } else {
        for (const added of change.addedNodes) walk(added, translateText, translateAttributes)
      }
    }
  })
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ATTRIBUTES,
  })
}
