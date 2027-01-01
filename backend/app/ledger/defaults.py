"""The chart of accounts a new organisation starts with. It can be changed freely."""

from app.ledger.models import AccountType, CashFlowSection

DEFAULT_ACCOUNTS: list[tuple[str, str, AccountType]] = [
    ("1000", "Cash on hand", AccountType.ASSET),
    ("1010", "Bank account", AccountType.ASSET),
    ("1100", "Accounts receivable", AccountType.ASSET),
    ("1200", "Inventory", AccountType.ASSET),
    ("1300", "Prepaid expenses", AccountType.ASSET),
    ("1500", "Equipment", AccountType.ASSET),
    ("1510", "Accumulated depreciation", AccountType.ASSET),
    ("2000", "Accounts payable", AccountType.LIABILITY),
    ("2100", "Sales tax payable", AccountType.LIABILITY),
    ("2200", "Accrued expenses", AccountType.LIABILITY),
    ("2300", "Loans payable", AccountType.LIABILITY),
    ("3000", "Owner's equity", AccountType.EQUITY),
    ("3100", "Retained earnings", AccountType.EQUITY),
    ("4000", "Sales", AccountType.INCOME),
    ("4100", "Other income", AccountType.INCOME),
    ("5000", "Cost of goods sold", AccountType.EXPENSE),
    ("6000", "Salaries and wages", AccountType.EXPENSE),
    ("6100", "Rent", AccountType.EXPENSE),
    ("6200", "Utilities", AccountType.EXPENSE),
    ("6300", "Office supplies", AccountType.EXPENSE),
    ("6400", "Marketing", AccountType.EXPENSE),
    ("6500", "Professional fees", AccountType.EXPENSE),
    ("6600", "Bank charges", AccountType.EXPENSE),
    ("6700", "Depreciation", AccountType.EXPENSE),
    ("6800", "Insurance", AccountType.EXPENSE),
    ("6900", "Other expenses", AccountType.EXPENSE),
]

# Accounts whose changes do not belong in the operating section of the cash flow statement.
DEFAULT_CASH_FLOW: dict[str, CashFlowSection] = {
    "1500": CashFlowSection.INVESTING,
    "2300": CashFlowSection.FINANCING,
}
