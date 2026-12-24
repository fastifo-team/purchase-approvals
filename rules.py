"""Who must approve a purchase.

Only pure functions here: no database, no web page. This is the file to read, and to change,
when the company changes its rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Amounts are in cents everywhere in the application.
FINANCE_ABOVE = 500_00
DIRECTOR_ABOVE = 5_000_00
QUOTE_ABOVE = 500_00
LATE_AFTER = 2  # working days in the same hands


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    role: str  # employee, manager, finance, director or buyer
    department: str
    away_until: date | None = None
    delegate_id: int | None = None


@dataclass(frozen=True)
class Stage:
    level: str  # manager, finance or director
    person: Person


def levels(total: int, budget_left: int) -> list[str]:
    """The levels an amount goes through. A purchase over budget always reaches the director."""
    over_budget = total > budget_left
    needed = ["manager"]
    if total > FINANCE_ABOVE or over_budget:
        needed.append("finance")
    if total > DIRECTOR_ABOVE or over_budget:
        needed.append("director")
    return needed


def approval_path(
    total: int, budget_left: int, requester: Person, people: dict[int, Person]
) -> list[Stage]:
    """The people who will decide, in order.

    Nobody approves their own request: their level is skipped, and if no one is left
    the request goes to the director, or to finance when the director is asking.
    """

    def holder(level: str) -> Person | None:
        for person in people.values():
            if person.role != level or person.id == requester.id:
                continue
            if level != "manager" or person.department == requester.department:
                return person
        return None

    wanted = levels(total, budget_left)
    path = [Stage(level, person) for level in wanted if (person := holder(level))]
    if not path:
        level = "finance" if requester.role == "director" else "director"
        path = [Stage(level, holder(level))]
    return path


def who_decides(person: Person, requester_id: int, people: dict[int, Person], today: date) -> Person:
    """The person, or whoever stands in while they are away. Never the requester."""
    current, seen = person, {person.id}
    while current.away_until and current.away_until >= today and current.delegate_id:
        stand_in = people[current.delegate_id]
        if stand_in.id in seen or stand_in.id == requester_id:
            break
        seen.add(stand_in.id)
        current = stand_in
    return current


def approvals_stand(old_total: int, new_total: int, same_supplier: bool) -> bool:
    """After a correction, approvals already given stand unless the purchase grew or changed hands."""
    return new_total <= old_total and same_supplier


def working_days(start: date, end: date) -> int:
    """Working days gone by between two dates: Saturdays and Sundays do not count."""
    return sum((start + timedelta(days=n)).weekday() < 5 for n in range(1, (end - start).days + 1))


def is_late(since: date, today: date) -> bool:
    return working_days(since, today) > LATE_AFTER
