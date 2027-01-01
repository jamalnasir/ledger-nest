type Cell = string | number | null | undefined

/** One CSV line per row. Cells with commas, quotes or line breaks are quoted. */
export function toCsv(rows: Cell[][]): string {
  const cell = (value: Cell) => {
    const text = value === null || value === undefined ? '' : String(value)
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
  }
  return rows.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n'
}

/** Saves rows as a CSV file. The leading mark makes Excel read it as UTF-8. */
export function downloadCsv(filename: string, rows: Cell[][]): void {
  const blob = new Blob(['\ufeff', toCsv(rows)], { type: 'text/csv;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
}

/** "1250.0000" becomes "1250.00": amounts in files carry two decimals unless more are needed. */
export function csvAmount(amount: string): string {
  return amount.replace(/(\.\d\d\d*?)0+$/, '$1')
}
