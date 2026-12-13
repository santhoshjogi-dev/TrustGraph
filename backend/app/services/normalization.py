"""Deterministic normalization functions for customer data (Stage 2).

Design rules:
- Each function takes one raw string value (or None) and returns the cleaned
  value (or None). They never raise, never invent data and never look at the
  database: pure, independently testable functions.
- Normalized values are used for comparison and storage. The original value is
  always kept separately in SourceRecord.original_data - we never overwrite it.
- Deterministic: the same input always produces the same output, which makes
  results explainable and repeatable (a core TrustGraph requirement).

These functions are deliberately simple and transparent. Stage 3 builds the
fuzzy matching engine (RapidFuzz) on top of these normalized values.
"""

import re

# Legal-entity suffixes that add no identity information ("Acme Industrial
# Pvt Ltd" and "Acme Industrial" are the same company for matching purposes).
_COMPANY_LEGAL_SUFFIXES = {
    "pvt",
    "private",
    "ltd",
    "limited",
    "inc",
    "incorporated",
    "llp",
    "llc",
    "corp",
    "corporation",
    "co",
    "company",
    "plc",
    "gmbh",
}

# Punctuation that acts as a word separator in names/addresses. Replaced by a
# space rather than removed, so "Global-Ventures" and "Global Ventures" match.
_PUNCTUATION_RE = re.compile(r"[^\w\s]")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Splits "98200 12345 / 98200 99999" and keeps only the first phone number.
_PHONE_SPLIT_RE = re.compile(r"\s*/\s*|\s*;\s*|\s*,\s*|\s+or\s+")
_NON_DIGIT_RE = re.compile(r"\D")

# URL scheme prefix, e.g. "https://".
_URL_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://")


def _clean_tokens(text: str) -> list[str]:
    """Lowercase, replace punctuation with spaces and split into tokens."""
    lowered = text.lower()
    no_punct = _PUNCTUATION_RE.sub(" ", lowered)
    return _MULTI_SPACE_RE.sub(" ", no_punct).strip().split()


def normalize_company_name(raw: str | None) -> str | None:
    """Lowercase, collapse whitespace, drop punctuation and legal suffixes.

    Examples:
        "Acme Industrial Pvt Ltd"              -> "acme industrial"
        "ACME Industrials Private Limited"     -> "acme industrials"
        "Global-Ventures, Inc."                -> "global ventures"
        "Ltd"                                  -> None (nothing left)
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    tokens = [token for token in _clean_tokens(text) if token not in _COMPANY_LEGAL_SUFFIXES]
    if not tokens:
        return None
    return " ".join(tokens)


def normalize_address(raw: str | None) -> str | None:
    """Lowercase, drop punctuation, collapse whitespace. Keeps house numbers
    and postal codes.

    Example: "No. 12, MG Road, Bangalore - 560001" -> "no 12 mg road bangalore 560001"
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    cleaned = _MULTI_SPACE_RE.sub(" ", _PUNCTUATION_RE.sub(" ", text.lower())).strip()
    return cleaned or None


def normalize_phone(raw: str | None) -> str | None:
    """Keep digits only; preserve a leading "+" and the country code.
    If the cell contains several numbers, keep the first one only.

    Examples:
        "+91 98765 43210"        -> "+919876543210"
        "(080) 4123-4567"        -> "08041234567"
        "98200 12345 / 98200 9"  -> "9820012345"
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    first = _PHONE_SPLIT_RE.split(text)[0].strip()
    if not first:
        return None

    is_international = first.startswith("+")
    digits = _NON_DIGIT_RE.sub("", first)
    if not digits:
        return None
    return f"+{digits}" if is_international else digits


def normalize_tax_id(raw: str | None) -> str | None:
    """Uppercase and remove spaces/hyphens (GSTIN and similar tax IDs).

    Example: "29 abcde 1234f 1z5" -> "29ABCDE1234F1Z5"
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    cleaned = re.sub(r"[\s\-]", "", text.upper())
    return cleaned or None


def normalize_email(raw: str | None) -> str | None:
    """Lowercase and trim. Values without "@" (or containing spaces) are not
    treated as emails and yield None instead of pretending they are one.
    """
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if not text or "@" not in text or " " in text:
        return None
    return text


def normalize_domain(raw: str | None) -> str | None:
    """Reduce a website value to the bare domain: scheme, path, query,
    port and a leading "www." are removed.

    Examples:
        "https://www.acme-industrial.com/about?x=1" -> "acme-industrial.com"
        "acme.com:8080"                             -> "acme.com"
        "localhost"                                 -> None (no dot)
    """
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if not text:
        return None

    text = _URL_SCHEME_RE.sub("", text)
    text = re.split(r"[/?#]", text, maxsplit=1)[0]
    text = text.split(":", 1)[0]
    if text.startswith("www."):
        text = text[4:]
    if not text or "." not in text or " " in text:
        return None
    return text
