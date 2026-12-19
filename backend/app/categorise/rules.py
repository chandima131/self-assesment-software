"""Keyword rules: the first, cheapest and most explainable layer.

Each rule says which words in a description map to which category. Rules only
apply in one direction (money in or money out), because "UBER" coming in is a
driver payout but "UBER" going out is a taxi.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    category: str
    direction: str  # in / out
    pattern: re.Pattern
    reason: str
    subcategory: str  # groups the same kind of transaction inside a category, e.g. "Fuel"


def _r(category: str, direction: str, subcategory: str, words: list[str], reason: str) -> Rule:
    alts = "|".join(words)
    return Rule(category, direction, re.compile(rf"(?<![A-Z0-9])(?:{alts})(?![A-Z0-9])"), reason, subcategory)


# Order matters: first match wins.
RULES: tuple[Rule, ...] = (
    # Transfers and movements that are never income or expense
    _r("transfer_out", "out", "Savings pots and accounts", [r"TRANSFER TO POT", r"TO SAVINGS", r"SAVINGS POT", r"ISA"], "Transfer to a savings pot or account"),
    _r("transfer_in", "in", "Savings pots and accounts", [r"TRANSFER FROM POT", r"FROM SAVINGS"], "Transfer back from a savings pot"),
    _r("tax_payment", "out", "Self Assessment and other tax", [r"HMRC", r"HM REVENUE", r"INLAND REVENUE"], "Payment to HMRC"),
    _r("loan_repayment", "out", "Buy now pay later", [r"FLEX", r"KLARNA", r"CLEARPAY", r"PAYPAL CREDIT"], "Buy now pay later repayment"),
    _r("loan_repayment", "out", "Credit cards", [r"CREDIT CARD", r"AMEX", r"BARCLAYCARD", r"CAPITAL ONE"], "Credit card repayment"),
    _r("loan_repayment", "out", "Loans and vehicle finance", [r"LOAN REPAYMENT", r"CLOSE ?BROS\w*", r"\w*MOTFIN", r"MOTOR FINANCE", r"CAR FINANCE"], "Loan or finance repayment"),
    _r("loan_in", "in", "Loans and credit", [r"LOAN", r"FLEX"], "Loan or credit received"),
    # Money in
    _r("savings_interest", "in", "Bank interest", [r"INTEREST", r"INT PAID", r"GROSS INTEREST"], "Interest paid by the bank"),
    _r("refund", "in", "Refunds", [r"REFUND", r"REVERSAL", r"CASHBACK", r"CHARGEBACK"], "Refund of an earlier payment"),
    _r("turnover", "in", "Card and online payment payouts", [r"STRIPE", r"PAYPAL", r"SUMUP", r"SQUARE", r"ZETTLE", r"IZETTLE", r"WORLDPAY", r"GOCARDLESS"], "Payout from a card or online payment provider"),
    _r("turnover", "in", "Platform and app earnings", [r"UBER", r"DELIVEROO", r"JUST ?EAT", r"BOLT", r"ETSY", r"EBAY", r"AMAZON PAYMENTS", r"AMAZON EU", r"SHOPIFY", r"FIVERR", r"UPWORK"], "Earnings paid by a selling or gig platform"),
    _r("turnover", "in", "Invoice payments", [r"INVOICE", r"INV[ -]?\d+"], "Customer paying an invoice"),
    # Money out: business expense headings
    _r("travel", "out", "Public transport and taxis", [r"TFL", r"TRAINLINE", r"NATIONAL RAIL", r"GWR", r"AVANTI", r"NORTHERN", r"LNER", r"TRANSPORT FOR WALES", r"TFW", r"NATIONAL EXPRESS", r"MEGABUS", r"UBER(?! EATS)", r"BOLT", r"ADDISON LEE"], "Public transport or taxi"),
    _r("travel", "out", "Fuel", [r"SHELL", r"BP", r"ESSO", r"TEXACO", r"JET", r"GULF", r"MFG", r"PETROL", r"FUEL", r"RONTEC"], "Fuel"),
    _r("travel", "out", "Parking, tolls and congestion", [r"RINGGO", r"PAYBYPHONE", r"NCP", r"PARKING", r"TUNNELS?", r"TOLL", r"DART ?CHARGE"], "Parking or road toll"),
    _r("travel", "out", "Vehicle tax, insurance and repairs", [r"DVLA", r"HALFORDS", r"KWIK FIT", r"MOT", r"EURO CAR PARTS", r"CAR WASH", r"ZEGO"], "Vehicle running cost"),
    _r("office", "out", "Phone and internet", [r"VODAFONE", r"EE", r"O2", r"THREE", r"GIFFGAFF", r"BT", r"PLUSNET", r"TALKTALK", r"VIRGIN MEDIA"], "Phone or internet bill"),
    _r("office", "out", "Software and subscriptions", [r"ADOBE", r"MICROSOFT", r"GOOGLE ?(?:WORKSPACE|GSUITE|CLOUD|STORAGE)", r"DROPBOX", r"ZOOM", r"SLACK", r"CANVA", r"OPENAI", r"ANTHROPIC", r"GITHUB"], "Business software"),
    _r("office", "out", "Website and domains", [r"GODADDY", r"NAMECHEAP", r"SQUARESPACE", r"WIX", r"SHOPIFY", r"1&1", r"IONOS"], "Website or domain"),
    _r("office", "out", "Stationery and postage", [r"STAPLES", r"RYMAN", r"VIKING", r"ROYAL MAIL", r"POST OFFICE"], "Stationery or postage"),
    _r("advertising", "out", "Online advertising", [r"FACEBK", r"META ADS", r"FACEBOOK ADS", r"GOOGLE ADS", r"LINKEDIN", r"TIKTOK ADS", r"MAILCHIMP"], "Advertising or marketing"),
    _r("advertising", "out", "Printing and promotion", [r"VISTAPRINT"], "Printed marketing"),
    _r("professional_fees", "out", "Accountancy and bookkeeping", [r"ACCOUNTANT", r"ACCOUNTANCY", r"XERO", r"QUICKBOOKS", r"FREEAGENT", r"SAGE"], "Accountancy or bookkeeping"),
    _r("professional_fees", "out", "Legal and registration", [r"SOLICITOR", r"COMPANIES HOUSE"], "Legal or registration fee"),
    _r("cash", "out", "Cash withdrawals", [r"CASH WITHDRAWAL", r"ATM", r"CASH AT"], "Cash withdrawal"),
    _r("finance_charges", "out", "Bank fees", [r"MONTHLY (?:ACCOUNT )?FEE", r"ACCOUNT FEE", r"OVERDRAFT FEE", r"LATE (?:PAYMENT )?FEE", r"UNARRANGED", r"BANK CHARGES?", r"NON-STERLING (?:TRANSACTION )?FEE"], "Bank charge"),
    _r("finance_charges", "out", "Payment processing fees", [r"STRIPE FEE", r"PAYPAL FEE"], "Payment provider fee"),
    _r("loan_interest", "out", "Interest on borrowing", [r"INTEREST", r"OVERDRAFT"], "Interest on borrowing"),
    _r("premises", "out", "Energy and water", [r"BRITISH GAS", r"OCTOPUS", r"EDF", r"E\.ON", r"EON", r"OVO", r"SCOTTISH POWER", r"SSE", r"BULB", r"WATER"], "Energy or water bill"),
    _r("premises", "out", "Business insurance", [r"HISCOX", r"SIMPLY BUSINESS"], "Business insurance"),
    _r("premises", "out", "Rent and rates", [r"BUSINESS RATES", r"RENT"], "Rent or business rates"),
    _r("cost_of_goods", "out", "Tools and building materials", [r"SCREWFIX", r"TOOLSTATION", r"WICKES", r"B ?& ?Q", r"B AND Q", r"TRAVIS PERKINS", r"JEWSON"], "Trade supplies or materials"),
    _r("cost_of_goods", "out", "Wholesale and stock", [r"BOOKER", r"MAKRO", r"COSTCO", r"ALIBABA", r"ALIEXPRESS"], "Stock bought wholesale"),
    # Money out: everyday personal spending
    _r("personal", "out", "Groceries", [r"TESCO", r"SAINSBURY'?S?", r"ASDA", r"ALDI", r"LIDL", r"MORRISONS", r"CO-OP", r"COOP", r"WAITROSE", r"ICELAND", r"SPAR", r"NISA", r"MCCOLLS", r"MCOLLS", r"FARMFOODS", r"ONE STOP", r"SUPERMARKET", r"MINI MARKET", r"M ?& ?S", r"MARKS ?& ?SPENCER", r"BUTCHERS?", r"HALAL"], "Groceries, treated as personal"),
    _r("personal", "out", "Eating out and takeaways", [r"MCDONALDS", r"KFC", r"BURGER KING", r"NANDOS?", r"PRET", r"GREGGS", r"STARBUCKS", r"COSTA", r"CAFFE NERO", r"DOMINOS", r"PIZZA", r"UBER EATS", r"DELIVEROO", r"JUST ?EAT"], "Food and drink, treated as personal"),
    _r("personal", "out", "Entertainment and subscriptions", [r"NETFLIX", r"SPOTIFY", r"DISNEY", r"PRIME VIDEO", r"PUREGYM", r"THE GYM"], "Personal subscription"),
    _r("personal", "out", "Shopping", [r"PRIMARK", r"ZARA", r"H ?& ?M", r"NEXT", r"SPORTS DIRECT", r"BOOTS", r"SUPERDRUG", r"T ?K ?MAXX"], "Personal shopping"),
    _r("personal", "out", "Betting and lottery", [r"BET365", r"PADDY ?POWER", r"WILLIAM HILL", r"LOTTERY"], "Gambling, personal"),
    _r("personal", "out", "Fines and court fees", [r"HMCOURTS"], "Fines are not allowable"),
)


def match(description: str, direction: str) -> Rule | None:
    text = description.upper()
    for rule in RULES:
        if rule.direction == direction and rule.pattern.search(text):
            return rule
    return None


_REF = re.compile(r"\b(REFERENCE|REF)\b.*$")
_NOISE = re.compile(r"\(.*?\)|\bGBR\b|\bGB\b|[^A-Z& ]")


def merchant_key(description: str) -> str:
    """Short key for 'the same payee', used to apply a user's correction to similar rows.

    'TESCO STORES 3433 WREXHAM GBR' -> 'TESCO STORES WREXHAM'
    'JANE TESTER (Faster Payments) Reference: INV 1' -> 'JANE TESTER'
    """
    text = _REF.sub("", description.upper())
    text = _NOISE.sub(" ", text)
    words = text.split()
    return " ".join(words[:3])


def owner_name_variants(name: str) -> list[str]:
    """'Jane Ann Tester' -> ['JANE ANN TESTER', 'JANE TESTER', 'TESTER JANE', 'TESTER J', 'J TESTER']."""
    parts = [p for p in re.split(r"\s+", name.upper().strip()) if p]
    if len(parts) < 2:
        return [" ".join(parts)] if parts else []
    first, last = parts[0], parts[-1]
    out = [" ".join(parts), f"{first} {last}", f"{last} {first}", f"{last} {first[0]}", f"{first[0]} {last}"]
    return list(dict.fromkeys(out))
