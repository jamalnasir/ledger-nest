# Features

Everything LedgerNest does today, area by area. The [README](../README.md) has the short version.

- FastAPI service with health checks, settings, and Alembic migrations
- Tenant isolation at the ORM and database level, with tests
- Sign-up and sign-in: Argon2 passwords, short-lived access tokens, and rotating refresh
  tokens in an httpOnly cookie, with theft detection
- Rate limiting on sign-in and sign-up, counted in Redis (per address, and per email)
- Two-factor sign-in with an authenticator app and recovery codes; a list of where an
  account is signed in, with sign-out of any of them; sign-in history
- Organisations: a user can belong to several and switch between them
- Companies: an organisation holds one or more companies, each a legal entity with its own
  books, currency, profile and document numbers
- Branches and departments: optional tags on journal entries, invoices and bills, with
  profit and loss for each one
- Roles: owner, admin, accountant, clerk, viewer, checked on every request
- Roles of your own: a level (none, view, draft, post, admin) for each part of the
  application, and a limit on how much a person may post
- A company can ask for a second person: whoever prepares a document cannot post it
- Members: invite people by email, change roles, limit a person to some companies, remove;
  an organisation always keeps an owner
- Audit log: append-only record of who changed what, written in the same transaction
- Optional demo mode with one demo login per role
- General ledger:
  - chart of accounts, with a default chart for each new organisation
  - financial years of twelve monthly periods that can be closed, reopened and locked
  - journal entries: drafts, posting, and reversal; a posted entry can never be changed
  - posted entries numbered per organisation with no gaps
  - `Idempotency-Key` header, so a retried request does not create a second entry
  - trial balance, and each account's entries with a running balance
  - profit and loss for any date range, and balance sheet as of any date
  - year-end closing, which moves the year's profit or loss to retained earnings and can
    be undone by reopening the year
  - opening balances for a company that moves from another system
- Products and services: a catalogue with the usual price, account and tax of each item
  for sales and for purchases. Choosing an item fills a line in. A report shows what was
  sold and bought of each.
- Inventory, for products whose stock is tracked:
  - warehouses, and the quantity and value of each item in each one, now or on any day
  - a bill puts stock in at what it cost (with any tax that cannot be claimed back); an
    invoice takes it out and posts its cost from inventory to cost of goods sold
  - average cost or first in, first out, chosen for the company
  - credit notes and vendor credits bring stock back or send it back
  - stock adjustments for opening stock, counts, damage and loss; transfers between
    warehouses
  - more than there is cannot be sold, and stock that has been sold on cannot be undone
    by voiding its bill
  - the history of each item, and a reorder level that marks low stock
  - the stock report shows the inventory account next to it, so a difference is seen
- Fixed assets: a register of equipment and other things kept for years; straight-line
  or declining-balance depreciation, posted for every asset up to a month end in one run
  that catches up missed months; disposal with the gain or loss; assets brought in
  part-depreciated from another system
- Foreign currency: invoices, bills, credit notes and payments in any currency, each at
  its own rate; exchange gains and losses posted when a document is settled at another
  rate; revaluation of what is open at a period end, taken back the next day; aged
  balances, the tax report and stock values all in the company's currency
- Budgets: a plan for each income and expense account over a financial year, compared
  with the books up to any date
- Loans: the repayment schedule of a loan in equal instalments, with each instalment
  split into principal and interest as it is paid
- Projects: jobs that gather invoices, bills, expenses and hours; income, costs and
  profit of each; unbilled time turned into a draft invoice
- Payroll: pay runs received from an HR or payroll system (or pasted in) as drafts, then
  checked and posted as one entry. Pay itself is not worked out here
- Approval workflows: for each kind of document, an amount from which a senior member
  must approve it before it is posted; nobody approves their own request, and a draft
  changed afterwards needs approving again. Approvers are emailed when a request is
  waiting, and the person who asked when it is decided
- Automation: rules that run once a day, or when asked: reminders by email for overdue
  invoices, and invoices made again every week, month, quarter or year
- Portals: a secret link gives a customer their invoices to download and pay, or a
  vendor their bills and what has been paid, with no account
- Online payment: a customer pays an invoice through a payment provider from the
  portal, and the payment is recorded when the provider's signed notification arrives.
  Stripe Checkout is built in; other providers are one class each
- Consolidation: the companies of an organisation added together account by account, in
  one currency. Accounts marked as between companies of the group are left out, and a
  difference between the two sides is shown
- Revenue recognition: income of an invoice held back as a liability and released in
  equal parts over the months it covers
- Cash forecast: the bank balance week by week, from open invoices as each customer
  usually pays, open bills and loan instalments; and a list of customers by how late
  they pay
- Entries to check: manual entries on a weekend, for a round amount or to a control
  account, entries posted long after their date, amounts far above what an account
  usually sees, and a vendor billing the same amount twice in a week
- Ask the books: a question in plain words, answered by the company's AI provider from
  a summary of its figures
- My organisations: for someone who belongs to several organisations, such as an
  outside accountant, each with its cash, overdue amounts and what is waiting
- Sales and receivables:
  - customers with payment terms, and tax rates
  - quotations: drafted, sent, accepted or declined, as PDF, and turned into an invoice
  - invoices and credit notes: drafts, posting, and voiding; posting numbers the document
    and posts its journal entry (receivables, income and tax)
  - payments received against one or more invoices; what is not applied stays on the
    customer's account as credit and can be applied later
  - invoices as PDF, and sent to the customer by email
  - customer statements and aged receivables as of any date
- Purchases and payables:
  - vendors with payment terms
  - purchase orders, which turn into draft bills
  - bills and vendor credits: drafts, posting, and voiding
  - a vendor's invoice number can be posted only once, so a bill is not entered twice
  - payments made against bills, and prepayments
  - expenses paid on the spot from a bank, cash or card account, posted as they are
    recorded, with tax taken out of the amount on the receipt
  - aged payables as of any date
- Tax, for any country: VAT, GST, sales tax or another tax are all set up as rates
  - kinds of rate: standard, zero-rated, exempt, out of scope, reverse charge
  - groups for taxes charged together, such as a federal and a state tax, each posted to
    its own account
  - prices with tax added or with tax included
  - a share of tax on purchases that can be claimed back; the rest is added to the cost
  - the reverse charge on bills: the tax is both owed and claimed
  - starting rates for seventeen countries, to check and change; what the tax and its
    registration number are called is set for each company
  - a tax report by rate for any dates, which agrees with the ledger
  - invoices show tax for each percentage, and can be downloaded as an electronic invoice
    (UBL 2.1, laid out after EN 16931)
- AI, off until it is connected and allowed: it only proposes, a person checks and saves,
  and every call is recorded
  - each company can connect Claude, OpenAI, Gemini or DeepSeek with its own key, stored
    encrypted; or the server can provide one
  - reads a vendor's bill or a receipt into a draft bill or expense to check
  - warns when a document looks like one already in the books
  - suggests accounts for expense lines, and what a bank statement line is
  - an admin sees what was asked, by whom, of which model
- Running it as a service for many organisations:
  - plans with limits (companies, members, documents and AI requests a month), features
    that a plan switches on, and trials; an organisation whose trial has ended can read
    and export its books but not change them
  - a platform area for the people who run the service: every organisation's plan and
    usage (never its books), suspending, and plans. Platform admins are named only from
    the server's command line
  - an installation for one business starts on a plan with no limits and needs none of this
- Operations: backup, restore and restore-check scripts; liveness and readiness checks; a
  request log and Prometheus-style metrics that hold no typed data; a content security
  policy and other security headers
- Banking:
  - bank accounts linked to ledger accounts
  - statement import from CSV, with lines imported before skipped
  - matching statement lines to the books, and posting entries for bank charges and the like
  - reconciliation to a statement's closing balance, which locks the matched lines
- Reports: trial balance, profit and loss, balance sheet, cash flow statement, aged
  receivables and payables; comparison with an earlier period; print or save as PDF, and
  CSV export
- Journal entries in a foreign currency, kept in both currencies at the rate entered
- Email: invitations to join an organisation, password reset, email confirmation
- A dashboard with cash, what is owed both ways, this year's result, and what needs attention
- React app with screens for all of the above
- English and Arabic, with right-to-left layout, on every screen. The Arabic has not been
  reviewed by a native-speaking accountant yet. Names you enter, PDFs, emails and most
  messages from the server stay as they are.
- The API is versioned: every route is under `/api/v1`
- Docker Compose stack: MySQL, Redis, migrations, API, Celery worker, nginx web
- CI: lint, type checks, tests on MySQL, migration check, Docker builds, browser tests
  against the whole stack, secret scan
