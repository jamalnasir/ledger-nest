# AI features

What the optional AI features do, and what they send to the provider you connect.

AI is off by default. To use it, an admin connects a provider under Settings, AI, with the
company's own API key, and allows AI for the company. The server can also provide one for
every company: set `AI_PROVIDER` in `.env` (see `.env.example`).

What the features read is sent to that provider: the bills and receipts that are uploaded,
line descriptions, bank statement lines, and the names of accounts, tax rates and vendors.
Uploaded files are not kept by LedgerNest. Nothing the AI returns is saved by itself: it
is shown as a proposal, checked against the company's own records, and a person saves it
through the usual forms.

The provider code has tests for the request each provider is sent, but it has not been
run against the live services in this repository's CI, which has no keys. Use "Test the
connection" after connecting one.

## Ask the books

The assistant answers a question from a summary of the company's figures that LedgerNest
works out and sends with the question: cash, income and expenses by month, what customers
owe and vendors are owed with the largest names, the biggest expense accounts, the cash
forecast, and counts of drafts and entries to check. It is not given the ledger to search
and cannot change anything. Its answer can be wrong: it is a reading of those figures, not
a report. Every question is recorded with the other AI calls.
