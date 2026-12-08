"""Pure-Python custody / default-bail arithmetic.

Default bail thresholds (CrPC s.167(2) proviso (a), carried over unchanged into
BNSS s.187(3)):
  - 90 days if the offence is punishable with death, imprisonment for life, or
    imprisonment for a term of not less than 10 years.
  - 60 days for every other offence.

No LLM involved here on purpose: this is exactly the kind of number a court
will check by hand, so it must be deterministic.
"""
from __future__ import annotations

import re
from datetime import date, datetime

SERIOUS_OFFENCE_THRESHOLD_DAYS = 90
OTHER_OFFENCE_THRESHOLD_DAYS = 60


_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y",
                 "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%d %B, %Y", "%d %b, %Y")
_DATE_IN_TEXT_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}")


def _parse_date(value: str | date) -> date:
    """Parses the date formats that actually show up in chargesheets and
    advocate answers (Indian day-first order: 14-08-2024, 14/08/2024,
    14.08.2024, 14 August 2024, ISO 2024-08-14), also when the date is
    embedded in a phrase such as "in judicial custody since 14-08-2024".
    Raises ValueError if no date can be found."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    candidates = [text] + _DATE_IN_TEXT_RE.findall(text)
    for candidate in candidates:
        candidate = candidate.strip().rstrip(".,")
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
    raise ValueError(f"Unrecognised date: {value!r}")


def parse_date_or_none(value) -> date | None:
    if not value:
        return None
    try:
        return _parse_date(value)
    except ValueError:
        return None


def days_in_custody(date_of_arrest: str | date, as_of: str | date | None = None) -> int:
    arrest = _parse_date(date_of_arrest)
    ref = _parse_date(as_of) if as_of else date.today()
    return max((ref - arrest).days, 0)


def default_bail_threshold(is_serious_offence: bool) -> int:
    return SERIOUS_OFFENCE_THRESHOLD_DAYS if is_serious_offence else OTHER_OFFENCE_THRESHOLD_DAYS


def is_default_bail_due(date_of_arrest: str | date, is_serious_offence: bool,
                         chargesheet_filed: bool, as_of: str | date | None = None) -> dict:
    """Returns a dict with the custody day count, the applicable threshold,
    and whether default/statutory bail is due. `chargesheet_filed=True` means
    default bail is no longer available on this ground regardless of days."""
    days = days_in_custody(date_of_arrest, as_of)
    threshold = default_bail_threshold(is_serious_offence)
    due = (not chargesheet_filed) and days > threshold
    return {
        "custody_days": days,
        "threshold_days": threshold,
        "chargesheet_filed": chargesheet_filed,
        "default_bail_due": due,
    }
