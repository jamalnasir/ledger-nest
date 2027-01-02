import { expect, test } from 'vitest'

import { parsePayLines } from './payroll-csv.ts'

test('pay lines are read from pasted text, skipping the headings', () => {
  const text = 'Code,Name,Gross,Deductions,Employer cost\nEMP-1,Sam,3000,600,300\nEMP-2\tKim\t2000\n'
  expect(parsePayLines(text)).toEqual({
    problems: [],
    lines: [
      { employee_code: 'EMP-1', employee_name: 'Sam', gross: '3000', deductions: '600', employer_cost: '300' },
      { employee_code: 'EMP-2', employee_name: 'Kim', gross: '2000', deductions: '0', employer_cost: '0' },
    ],
  })
})

test('a line that cannot be read is reported, not dropped in silence', () => {
  const { lines, problems } = parsePayLines('EMP-1,Sam,3000\nEMP-2,,abc\nEMP-3,Lee,1000,x')
  expect(lines).toHaveLength(1)
  expect(problems).toEqual([
    'Line 2: give a name and a gross amount',
    'Line 3: the deductions or the employer cost is not an amount',
  ])
})
