"""Categories a transaction can be given.

Expense categories follow the expense headings on HMRC's SA103F (self-employment,
full) form. A financial expert should confirm the mapping before launch.

group:
  income      money in that counts as taxable income
  expense     money out that is an allowable business expense
  review      not sure yet, needs a person (or AI) to decide
  excluded    money that is not income or expense for tax (transfers, personal, tax paid)
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    code: str
    label: str
    direction: str  # in / out
    group: str  # income / expense / review / excluded
    hmrc: str | None = None  # where it goes on the return
    note: str | None = None


CATEGORIES: tuple[Category, ...] = (
    # ---- Money in ----
    Category("turnover", "Turnover (sales and fees)", "in", "income", "SA103 Turnover"),
    Category("other_business_income", "Other business income", "in", "income", "SA103 Any other business income"),
    Category("savings_interest", "Bank and savings interest", "in", "income", "SA100 Untaxed UK interest",
             "Not self-employment income; reported separately on the main return"),
    Category("income_review", "Money in, needs review", "in", "review", None,
             "Could be a sale or personal money; confirm"),
    Category("refund", "Refunds", "in", "excluded", None, "Reduces the original purchase, not income"),
    Category("personal_in", "Personal money received", "in", "excluded", None,
             "Gifts, money from family or friends, not taxable"),
    Category("transfer_in", "Transfer from own account", "in", "excluded", None),
    Category("loan_in", "Loan or credit received", "in", "excluded", None, "Borrowed money is not income"),
    # ---- Money out: SA103F allowable expense headings ----
    Category("cost_of_goods", "Cost of goods bought for resale or goods used", "out", "expense", "SA103F Cost of goods"),
    Category("subcontractors", "Construction industry: payments to subcontractors", "out", "expense", "SA103F CIS subcontractors"),
    Category("staff_costs", "Wages, salaries and other staff costs", "out", "expense", "SA103F Staff costs"),
    Category("travel", "Car, van and travel expenses", "out", "expense", "SA103F Car, van and travel",
             "Only business journeys are allowable"),
    Category("premises", "Rent, rates, power and insurance costs", "out", "expense", "SA103F Premises",
             "If working from home, only the business share is allowable"),
    Category("repairs", "Repairs and maintenance of property and equipment", "out", "expense", "SA103F Repairs"),
    Category("office", "Phone, fax, stationery and other office costs", "out", "expense", "SA103F Office costs"),
    Category("advertising", "Advertising and business entertainment costs", "out", "expense", "SA103F Advertising",
             "Business entertainment is not allowable"),
    Category("loan_interest", "Interest on bank and other loans", "out", "expense", "SA103F Interest"),
    Category("finance_charges", "Bank, credit card and other financial charges", "out", "expense", "SA103F Financial charges"),
    Category("professional_fees", "Accountancy, legal and other professional fees", "out", "expense", "SA103F Professional fees"),
    Category("other_expenses", "Other business expenses", "out", "expense", "SA103F Other expenses"),
    Category("expense_review", "Money out, needs review", "out", "review", None,
             "Could be business or personal; confirm"),
    # ---- Money out: not allowable ----
    Category("personal", "Personal spending (not allowable)", "out", "excluded", None),
    Category("tax_payment", "Tax paid to HMRC", "out", "excluded", None, "Income tax is not an allowable expense"),
    Category("loan_repayment", "Loan and credit repayments", "out", "excluded", None,
             "Capital repayments are not allowable; interest may be"),
    Category("transfer_out", "Transfer to own account or savings", "out", "excluded", None),
    Category("cash", "Cash withdrawals", "out", "review", None, "Ask what the cash was spent on"),
)

BY_CODE = {c.code: c for c in CATEGORIES}


def get(code: str) -> Category:
    return BY_CODE[code]


def for_direction(direction: str) -> list[Category]:
    return [c for c in CATEGORIES if c.direction == direction]


def review_code(direction: str) -> str:
    return "income_review" if direction == "in" else "expense_review"
