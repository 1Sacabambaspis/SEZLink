"""Profile fields that an owner can confirm from an uploaded document, and where each confirmed value came from.

A value confirmed from a file is recorded with the file, the place in it and who confirmed it. When the owner later
types over that field, the record is dropped: the value is then the owner's own statement, not something a file says.
"""
from __future__ import annotations

from typing import Any

from ..demo_content import DISTRICT_NAME
from ..models import SME

# Field on the business profile -> how it is named to a person.
PROFILE_FACTS: dict[str, str] = {
    "capacity_value": "Monthly capacity",
    "employee_count": "Staff count",
    "district": "Business location",
    "registration_number": "Business registration number",
    "year_established": "Year established",
}


def normalise_fact(field: str, value: Any, unit: str | None = None) -> tuple[Any, str | None]:
    """Checks a value the way the profile form does and returns it ready to store, with its unit.

    Raises ValueError with a message written for the person who is confirming."""
    if field not in PROFILE_FACTS:
        raise ValueError(f"{field} is not a business detail that can be confirmed from a file.")
    text = str(value).strip()
    if field == "district":
        key = next((k for k, name in DISTRICT_NAME.items() if name.lower() == text.lower()), None)
        if key is None:
            raise ValueError(f"{text} is not one of the districts this platform covers.")
        return key, None
    if field in ("employee_count", "year_established"):
        try:
            number = int(float(text.replace(",", "")))
        except ValueError:
            raise ValueError(f"{PROFILE_FACTS[field]} must be a whole number, not {text}.") from None
        low, high = (1, 100000) if field == "employee_count" else (1900, 2030)
        if not low <= number <= high:
            raise ValueError(f"{PROFILE_FACTS[field]} must be between {low} and {high}.")
        return number, None
    if field == "capacity_value":
        try:
            number = float(text.replace(",", ""))
        except ValueError:
            raise ValueError(f"{PROFILE_FACTS[field]} must be a number, not {text}.") from None
        if number < 0:
            raise ValueError(f"{PROFILE_FACTS[field]} cannot be negative.")
        return number, (unit or "").strip()[:60] or None
    if not text:
        raise ValueError(f"{PROFILE_FACTS[field]} is empty in this file.")
    return text[:60], None


def confirm_fact(sme: SME, field: str, value: Any, unit: str | None, source: dict[str, Any]) -> None:
    """Stores a value confirmed from a file on the profile, with where it came from.

    `source` names the file, the place in it and the person who confirmed; it is shown beside the field afterwards."""
    clean, clean_unit = normalise_fact(field, value, unit)
    setattr(sme, field, clean)
    if field == "capacity_value" and clean_unit:
        sme.capacity_unit = clean_unit
    # A fresh object each time: the column notices a change only when it is handed something that compares as different.
    sources = dict(sme.profile_sources or {})
    sources[field] = source
    sme.profile_sources = sources


def forget_sources(sme: SME, fields: list[str]) -> list[str]:
    """Drops the record of where a value came from, for fields the owner has just typed over. Returns those fields."""
    sources = dict(sme.profile_sources or {})
    dropped = [f for f in fields if f in sources]
    for f in dropped:
        sources.pop(f)
    if dropped:
        sme.profile_sources = sources or None
    return dropped


__all__ = ["PROFILE_FACTS", "confirm_fact", "forget_sources", "normalise_fact"]
