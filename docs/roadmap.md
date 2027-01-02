# Roadmap

What has been built, in the order it was built, and what has not.

Done:

1. Foundation: sign-in, organisations, roles, audit log, invitations, password reset
2. General ledger: journals, posting and reversal, periods, financial statements, year-end
   closing, entries in a foreign currency
3. Sales and receivables: customers, invoices, credit notes, payments, statements
4. Purchases and payables: vendors, purchase orders, bills, vendor credits, payments
5. Banking: statement import, matching, reconciliation
6. Reports: cash flow, comparisons, exports, dashboard
7. Companies, branches and departments, roles of your own, posting limits, two-factor
   sign-in, document numbers, opening balances, Arabic with right-to-left layout
8. Tax for any country: kinds of rate, groups, tax-inclusive prices, reverse charge,
   country presets, tax report, electronic invoices

9. Everyday transactions: products and services, quotations, expenses
10. First AI features: reading bills and receipts, account and bank match suggestions,
    duplicate warnings, with a choice of provider
11. Running it as a service: plans, limits and trials, a platform admin area, backups
    with a restore check, monitoring, security hardening
12. Inventory: warehouses, stock from bills and invoices, average and first in, first
    out costing, adjustments and transfers
13. Fixed assets and depreciation; documents in foreign currencies with exchange gains,
    losses and revaluation
14. Budgets, loans, projects with time, and payroll runs from an HR system
15. Approval workflows, automation rules, customer and vendor portals, online payment
16. Consolidation, revenue recognition, a cash forecast, late payers, entries to check,
    an assistant that answers questions about the books, and a screen for accountants
    with several clients

Not built yet:

- Bank accounts held in a foreign currency, a table of daily exchange rates, quotations
  and purchase orders in a foreign currency, and statements for a customer invoiced in
  several currencies
- Refunds of customer and vendor credit
- Vendor statements, and sending purchase orders by email
- Goods received against a purchase order, and part-billing an order
- Bank feeds, and matching one statement line to several entries
- Budgets, recurring documents; depreciation by units of use; revaluing or impairing an
  asset; part disposals
- Batches, serial numbers and expiry dates; landed costs; assemblies made from parts;
  stock reserved by an order; selling more than is in stock
- Sending quotations by email, and attaching receipts to expenses
- Tax returns in each country's own layout, and filing them; sending electronic invoices
  through a network such as Peppol; national rules on top of EN 16931
- Withholding tax, and tax worked out on cash received rather than on invoices
- Working pay out (tax, leave, payslips): that belongs to the HR system, which sends its
  runs to `POST /api/v1/payroll/runs`
- In consolidation: taking out balances between the companies, and converting at
  different rates for the balance sheet and the profit and loss
- Revenue recognised by milestones or usage rather than evenly by month
- A forecast that includes sales not yet invoiced, payroll and tax payments
- An assistant that can look up single documents or make entries
- Budgets by branch or department, loans with irregular repayments, and project tags on
  single lines rather than whole documents
- Taking payment for plans, and a way for an organisation to change its own plan
- Approval in several steps, and emails to approvers; refunds and part payments through
  the payment provider; vendors uploading invoices in their portal; automation rules
  beyond reminders and recurring invoices
- Arabic for every screen and for PDFs
- Opening balances for each customer and vendor
