import { isAmount } from '../../utils/decimal.ts'

export interface ParsedLine {
  employee_code: string | null
  employee_name: string
  gross: string
  deductions: string
  employer_cost: string
}

/**
 * Reads pay lines pasted from a spreadsheet or an export: one person a line, as
 * code, name, gross, deductions, employer cost. Tabs, commas and semicolons all
 * separate the columns. A first line of headings is skipped.
 */
export function parsePayLines(text: string): { lines: ParsedLine[]; problems: string[] } {
  const lines: ParsedLine[] = []
  const problems: string[] = []
  text
    .split(/\r?\n/)
    .map((row) => row.trim())
    .filter((row) => row !== '')
    .forEach((row, index) => {
      const cells = row.split(/\t|;|,/).map((cell) => cell.trim().replace(/^"|"$/g, ''))
      const [code = '', name = '', gross = '', deductions = '', employerCost = ''] = cells
      // A heading row has words where the gross pay should be.
      if (index === 0 && !isAmount(gross)) return
      if (name === '' || !isAmount(gross)) {
        problems.push(`Line ${index + 1}: give a name and a gross amount`)
        return
      }
      if ((deductions !== '' && !isAmount(deductions)) || (employerCost !== '' && !isAmount(employerCost))) {
        problems.push(`Line ${index + 1}: the deductions or the employer cost is not an amount`)
        return
      }
      lines.push({
        employee_code: code || null,
        employee_name: name,
        gross,
        deductions: deductions || '0',
        employer_cost: employerCost || '0',
      })
    })
  return { lines, problems }
}
