"""Exact normalisation rules (docs/ARCHITECTURE.md).

These rules are the product: they change only by spec amendment
with benchmark re-runs. Everything here is deterministic and
stdlib-only.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

ZERO_DECIMAL_CURRENCIES = {"JPY", "KRW", "VND", "CLP", "ISK", "UGX"}

# ---------------------------------------------------------------- amounts

_CURRENCY_SYMBOLS = "₹$€£¥"
_AMOUNT_NOISE = re.compile(r"[\s,]")


def parse_amount_minor(raw: str, currency: str = "") -> int | None:
    """Parse a display amount to integer minor units, or None.

    Handles thousands separators (Western and Indian grouping -
    commas are simply removed), currency symbols, a trailing Dr/Cr,
    and parentheses for negatives. Decimal convention is a point;
    a comma is always a grouping separator, never a decimal mark.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()
    low = s.lower()
    if low.endswith("dr"):
        s = s[:-2].strip()
    elif low.endswith("cr"):
        negative = True
        s = s[:-2].strip()
    if s.startswith("-"):
        negative = True
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()
    for sym in _CURRENCY_SYMBOLS:
        s = s.replace(sym, "")
    s = _AMOUNT_NOISE.sub("", s)
    if not s:
        return None
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    exponent = 0 if (currency or "").upper() in ZERO_DECIMAL_CURRENCIES else 2
    minor = value.scaleb(exponent)
    if minor != minor.to_integral_value():
        # Sub-minor-unit precision in the source: not a payable
        # amount we can reason about exactly. Refuse, don't round.
        return None
    result = int(minor)
    return -result if negative else result


# ---------------------------------------------------------------- dates

DEFAULT_DATE_FORMATS = [
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %b %y",
    "%d-%b-%y",
    "%m/%d/%Y",
]


def parse_date(raw: str, formats: list[str] | None = None) -> date | None:
    """Parse against the declared formats, in order. Ambiguity is
    resolved by declaration order only (ARCHITECTURE.md)."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    for fmt in formats or DEFAULT_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- invoice numbers

_INVOICE_SEPARATORS = re.compile(r"[\s\-/\.]+")


def normalise_invoice_number(raw: str) -> str:
    """NFKC, uppercase, separators removed, leading zeros stripped
    (an all-zeros number keeps one zero)."""
    if raw is None:
        return ""
    s = unicodedata.normalize("NFKC", str(raw)).upper()
    s = _INVOICE_SEPARATORS.sub("", s)
    s = s.strip()
    if not s:
        return ""
    stripped = s.lstrip("0")
    if stripped:
        # Leading zeros may sit after a letter prefix (INV-0042):
        # strip zeros at the start of the trailing digit run too.
        m = re.match(r"^([A-Z]+)0+(\d.*)$", s)
        if m and stripped == s:
            return m.group(1) + m.group(2)
        return stripped
    return "0"


_PREFIX_SPLIT = re.compile(r"^([A-Z]+)(\d.*)$")


def strip_series_prefixes(numbers: list[str]) -> dict[str, str]:
    """Map each normalised number to its canonical form, removing a
    single leading alphabetic prefix only where the same vendor's
    other numbers prove the prefix is a series marker (the bare
    digit form also occurs). Without that proof the prefix stays.
    """
    present = set(numbers)
    series_prefixes: set[str] = set()
    for n in numbers:
        m = _PREFIX_SPLIT.match(n)
        if m and m.group(2) in present:
            series_prefixes.add(m.group(1))
    canonical: dict[str, str] = {}
    for n in numbers:
        m = _PREFIX_SPLIT.match(n)
        if m and m.group(1) in series_prefixes:
            canonical[n] = m.group(2)
        else:
            canonical[n] = n
    return canonical


def levenshtein(a: str, b: str, cap: int = 3) -> int:
    """Levenshtein distance, early-exiting above `cap` (returns
    cap + 1). DET-2 only ever cares about distances <= 2."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        row_min = i
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            current.append(value)
            row_min = min(row_min, value)
        if row_min > cap:
            return cap + 1
        previous = current
    return previous[-1]


def is_prefix_extension(a: str, b: str, max_extra: int = 3) -> bool:
    """One normalised number is a strict prefix of the other, with
    length difference <= max_extra (DET-2's extension case)."""
    if a == b:
        return False
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return len(long_) - len(short) <= max_extra and long_.startswith(short)


# ---------------------------------------------------------------- names & identifiers

_LEGAL_SUFFIXES = {
    "LTD", "LIMITED", "PVT", "PRIVATE", "LLP", "INC", "LLC", "GMBH",
    "PLC", "CO", "COMPANY", "CORP", "CORPORATION", "SA", "AG", "BV",
    "PTY", "SDN", "BHD", "SRL", "KK", "AND", "&",
}
_NAME_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalise_name(raw: str) -> str:
    """NFKC, case-folded, punctuation removed, legal-suffix tokens
    removed, whitespace collapsed."""
    if raw is None:
        return ""
    s = unicodedata.normalize("NFKC", str(raw)).casefold()
    s = _NAME_PUNCT.sub(" ", s)
    tokens = [t for t in s.split() if t.upper() not in _LEGAL_SUFFIXES]
    return " ".join(tokens)


def name_tokens(normalised: str) -> frozenset[str]:
    return frozenset(normalised.split())


def token_set_ratio(a: frozenset[str], b: frozenset[str]) -> float:
    """Sorensen-Dice over token sets: 2|A n B| / (|A| + |B|)."""
    if not a or not b:
        return 0.0
    return 2.0 * len(a & b) / (len(a) + len(b))


def normalise_tax_id(raw: str) -> str:
    if raw is None:
        return ""
    return re.sub(r"[\s\-]", "", str(raw)).upper()


def normalise_account(raw: str) -> str:
    """Digits (and letters, for IBANs) only, uppercased."""
    if raw is None:
        return ""
    return re.sub(r"[^0-9A-Za-z]", "", str(raw)).upper()


_ACCOUNT_SALT = "apshield-v1"


def account_hash(raw: str) -> str:
    """Salted hash for equality checks; the full account number is
    never stored by the scanner. The salt is a fixed application
    constant so reports stay reproducible run over run."""
    acct = normalise_account(raw)
    if not acct:
        return ""
    return hashlib.sha256(f"{_ACCOUNT_SALT}:{acct}".encode("utf-8")).hexdigest()


def account_mask(raw: str) -> str:
    acct = normalise_account(raw)
    if not acct:
        return ""
    return ("*" * max(0, len(acct) - 4)) + acct[-4:] if len(acct) > 4 else acct


def normalise_domain(raw: str) -> str:
    if raw is None:
        return ""
    s = str(raw).strip().lower()
    if "@" in s:
        s = s.rsplit("@", 1)[-1]
    return s.strip().rstrip(".")


FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "hotmail.com", "outlook.com",
    "rediffmail.com", "proton.me", "protonmail.com", "icloud.com",
    "live.com", "msn.com", "aol.com", "mail.com", "zoho.com",
}
