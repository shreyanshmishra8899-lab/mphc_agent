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

from datetime import date, datetime

SERIOUS_OFFENCE_THRESHOLD_DAYS = 90
OTHER_OFFENCE_THRESHOLD_DAYS = 60


def _parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%Y-%m-%d").date()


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
