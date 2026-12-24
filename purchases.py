"""Purchase requests: storage and everything that can happen to them."""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import rules

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, department TEXT NOT NULL,
    away_until TEXT, delegate_id INTEGER REFERENCES people(id));
CREATE TABLE IF NOT EXISTS budgets (
    department TEXT, year INTEGER, amount INTEGER NOT NULL, PRIMARY KEY (department, year));
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY, requester_id INTEGER NOT NULL REFERENCES people(id),
    department TEXT NOT NULL, title TEXT NOT NULL, reason TEXT NOT NULL, supplier TEXT NOT NULL,
    needed_by TEXT NOT NULL, total INTEGER NOT NULL CHECK (total > 0),
    status TEXT NOT NULL CHECK (status IN ('pending', 'returned', 'approved', 'refused', 'cancelled')),
    round INTEGER NOT NULL DEFAULT 1, since TEXT NOT NULL, created_at TEXT NOT NULL, closed_at TEXT,
    order_number TEXT UNIQUE, quote_name TEXT, quote BLOB);
CREATE TABLE IF NOT EXISTS lines (
    request_id INTEGER NOT NULL REFERENCES requests(id), position INTEGER, label TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0), unit_price INTEGER NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (request_id, position));
CREATE TABLE IF NOT EXISTS stages (
    id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id),
    round INTEGER NOT NULL, position INTEGER NOT NULL, level TEXT NOT NULL,
    person_id INTEGER NOT NULL REFERENCES people(id), decision TEXT, comment TEXT,
    decided_by INTEGER REFERENCES people(id), decided_at TEXT, UNIQUE (request_id, round, position));
CREATE TABLE IF NOT EXISTS order_numbers (year INTEGER PRIMARY KEY, last INTEGER NOT NULL);

-- The history can only grow: the database itself refuses to change or delete a line.
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id), at TEXT NOT NULL,
    person_id INTEGER NOT NULL REFERENCES people(id), action TEXT NOT NULL, comment TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS history_is_final_1 BEFORE UPDATE ON history
    BEGIN SELECT RAISE(ABORT, 'the history cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS history_is_final_2 BEFORE DELETE ON history
    BEGIN SELECT RAISE(ABORT, 'the history cannot be deleted'); END;
"""
DECISIONS = {"approve": "approved", "return": "returned", "refuse": "refused"}
QUOTE_TYPES = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8"}


class NotAllowed(Exception):
    """The operation was refused. The argument is the key of the text to show."""


@dataclass
class Draft:
    """What a person typed in the form, checked."""

    title: str = ""
    supplier: str = ""
    reason: str = ""
    needed_by: str = ""
    lines: list[tuple[str, int, int]] = field(default_factory=list)
    quote: tuple[str, bytes] | None = None
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(quantity * price for _, quantity, price in self.lines)


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(f"BEGIN IMMEDIATE; {SCHEMA} COMMIT;")


@contextmanager
def transaction(conn: sqlite3.Connection):
    """All or nothing. The lock is taken at once, so two people cannot decide at the same time."""
    if conn.in_transaction:  # part of a larger one
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


# ---------------------------------------------------------------- reading


def people(conn) -> dict[int, rules.Person]:
    found = {}
    for row in conn.execute("SELECT * FROM people ORDER BY id"):
        away = date.fromisoformat(row["away_until"]) if row["away_until"] else None
        found[row["id"]] = rules.Person(
            row["id"], row["name"], row["role"], row["department"], away, row["delegate_id"]
        )
    return found


def budget_left(conn, department: str, year: int) -> int:
    budget = conn.execute(
        "SELECT amount FROM budgets WHERE department = ? AND year = ?", (department, year)
    ).fetchone()
    spent = conn.execute(
        "SELECT COALESCE(SUM(total), 0) FROM requests"
        " WHERE department = ? AND status = 'approved' AND substr(closed_at, 1, 4) = ?",
        (department, str(year)),
    ).fetchone()[0]
    return (budget["amount"] if budget else 0) - spent


def get(conn, request_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        raise NotAllowed("error.unknown")
    return row


def lines(conn, request_id: int) -> list[sqlite3.Row]:
    query = "SELECT * FROM lines WHERE request_id = ? ORDER BY position"
    return conn.execute(query, (request_id,)).fetchall()


def stages(conn, request: sqlite3.Row) -> list[sqlite3.Row]:
    query = "SELECT * FROM stages WHERE request_id = ? AND round = ? ORDER BY position"
    return conn.execute(query, (request["id"], request["round"])).fetchall()


def history(conn, request_id: int) -> list[sqlite3.Row]:
    query = "SELECT * FROM history WHERE request_id = ? ORDER BY id"
    return conn.execute(query, (request_id,)).fetchall()


def holder(conn, request: sqlite3.Row, everyone: dict[int, rules.Person], today: date):
    """Whoever the request is waiting for: an approver, the requester, or nobody."""
    if request["status"] == "returned":
        return everyone[request["requester_id"]]
    stage = current_stage(conn, request)
    if stage is None:
        return None
    return rules.who_decides(everyone[stage["person_id"]], request["requester_id"], everyone, today)


def current_stage(conn, request: sqlite3.Row) -> sqlite3.Row | None:
    if request["status"] != "pending":
        return None
    return next((s for s in stages(conn, request) if s["decision"] is None), None)


def open_requests(conn) -> list[sqlite3.Row]:
    query = "SELECT * FROM requests WHERE status IN ('pending', 'returned') ORDER BY since, id"
    return conn.execute(query).fetchall()


def closed_requests(conn, limit: int = -1) -> list[sqlite3.Row]:
    query = "SELECT * FROM requests WHERE closed_at IS NOT NULL ORDER BY closed_at DESC LIMIT ?"
    return conn.execute(query, (limit,)).fetchall()


# ---------------------------------------------------------------- checking what was typed


def read_amount(text: str) -> int | None:
    """Cents from "1240", "1,240.50", "1 240,50"… or None if it is not an amount."""
    text = re.sub(r"[\s\u00a0\u202f€]", "", text)
    whole, _, cents = re.sub(r"[.,](\d{1,2})$", r"|\1", text).partition("|")
    whole = re.sub(r"[.,](?=\d{3}(\D|$))", "", whole)
    if not re.fullmatch(r"\d{1,9}", whole):
        return None
    return int(whole) * 100 + int((cents + "00")[:2])


def read_draft(form: dict, lists: dict, files: dict, today: date, has_quote: bool = False) -> Draft:
    draft = Draft(*(form.get(name, "").strip()[:300] for name in ("title", "supplier", "reason", "needed_by")))
    for name in ("title", "supplier", "reason"):
        if not getattr(draft, name):
            draft.errors[name] = "error.empty"
    try:
        if date.fromisoformat(draft.needed_by) < today:
            draft.errors["needed_by"] = "error.past"
    except ValueError:
        draft.errors["needed_by"] = "error.date"
    columns = (lists.get(name, []) for name in ("label", "quantity", "price"))
    for label, quantity, price in zip(*columns):
        if not (label.strip() or price.strip()):
            continue
        cents = read_amount(price)
        if not label.strip() or cents is None or not re.fullmatch(r"[1-9]\d{0,4}", quantity.strip()):
            draft.errors["lines"] = "error.line"
            continue
        draft.lines.append((label.strip()[:200], int(quantity), cents))
    if draft.total <= 0:
        draft.errors.setdefault("lines", "error.no_line")
    if quote := files.get("quote"):
        signature = QUOTE_TYPES.get(Path(quote.name).suffix.lower())
        if signature and quote.content.startswith(signature):
            draft.quote = (quote.name, quote.content)
        else:
            draft.errors["quote"] = "error.quote_type"
    elif draft.total > rules.QUOTE_ABOVE and not has_quote:
        draft.errors["quote"] = "error.quote_missing"
    return draft


# ---------------------------------------------------------------- operations


def create(conn, requester: rules.Person, draft: Draft, now: datetime) -> int:
    with transaction(conn):
        moment = now.isoformat(" ", "minutes")
        request_id = conn.execute(
            "INSERT INTO requests (requester_id, department, title, reason, supplier, needed_by, total,"
            " status, since, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (requester.id, requester.department, draft.title, draft.reason, draft.supplier,
             draft.needed_by, draft.total, moment, moment),
        ).lastrowid
        _save_content(conn, request_id, draft)
        _open_round(conn, request_id, 1, requester, draft.total, now)
        _note(conn, request_id, now, requester, "created")
    return request_id


def resubmit(conn, request_id: int, requester: rules.Person, draft: Draft, now: datetime) -> None:
    """The requester corrects a request that was sent back."""
    with transaction(conn):
        request = get(conn, request_id)
        if request["status"] != "returned" or request["requester_id"] != requester.id:
            raise NotAllowed("error.moved")
        same_supplier = draft.supplier == request["supplier"]
        given = {}
        if rules.approvals_stand(request["total"], draft.total, same_supplier):
            given = {s["person_id"]: s for s in stages(conn, request) if s["decision"] == "approved"}
        conn.execute(
            "UPDATE requests SET title = ?, reason = ?, supplier = ?, needed_by = ?, total = ?,"
            " status = 'pending', round = round + 1, since = ? WHERE id = ?",
            (draft.title, draft.reason, draft.supplier, draft.needed_by, draft.total,
             now.isoformat(" ", "minutes"), request_id),
        )
        conn.execute("DELETE FROM lines WHERE request_id = ?", (request_id,))
        _save_content(conn, request_id, draft)
        _open_round(conn, request_id, request["round"] + 1, requester, draft.total, now, given)
        _note(conn, request_id, now, requester, "resubmitted")
        if current_stage(conn, get(conn, request_id)) is None:
            _close(conn, request_id, requester, "approved", now)  # the approvals given are enough


def decide(
    conn, request_id: int, stage_id: int, person: rules.Person, decision: str, comment: str, now: datetime
) -> str:
    """Approve, send back or refuse. Returns the new status of the request."""
    result = DECISIONS.get(decision)
    comment = comment.strip()[:1000]
    if result is None:
        raise NotAllowed("error.decision")
    if result != "approved" and not comment:
        raise NotAllowed("error.comment")
    with transaction(conn):
        request = get(conn, request_id)
        stage = current_stage(conn, request)
        if stage is None or stage["id"] != stage_id:
            raise NotAllowed("error.moved")
        everyone = people(conn)
        stand_in = rules.who_decides(
            everyone[stage["person_id"]], request["requester_id"], everyone, now.date()
        )
        if person.id not in (stage["person_id"], stand_in.id):
            raise NotAllowed("error.not_yours")
        moment = now.isoformat(" ", "minutes")
        conn.execute(
            "UPDATE stages SET decision = ?, comment = ?, decided_by = ?, decided_at = ? WHERE id = ?",
            (result, comment, person.id, moment, stage_id),
        )
        _note(conn, request_id, now, person, result, comment)
        if result == "approved" and current_stage(conn, request) is not None:
            conn.execute("UPDATE requests SET since = ? WHERE id = ?", (moment, request_id))
            return "pending"
        _close(conn, request_id, person, result, now)
        return result


def cancel(conn, request_id: int, requester: rules.Person, now: datetime) -> None:
    with transaction(conn):
        request = get(conn, request_id)
        if request["requester_id"] != requester.id or request["closed_at"]:
            raise NotAllowed("error.moved")
        moment = now.isoformat(" ", "minutes")
        conn.execute(
            "UPDATE requests SET status = 'cancelled', closed_at = ? WHERE id = ?", (moment, request_id)
        )
        _note(conn, request_id, now, requester, "cancelled")


# ---------------------------------------------------------------- inside a transaction


def _save_content(conn, request_id: int, draft: Draft) -> None:
    conn.executemany(
        "INSERT INTO lines (request_id, position, label, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
        [(request_id, position, *line) for position, line in enumerate(draft.lines, 1)],
    )
    if draft.quote:
        conn.execute("UPDATE requests SET quote_name = ?, quote = ? WHERE id = ?", (*draft.quote, request_id))


def _open_round(conn, request_id, number, requester, total, now, given=None) -> None:
    """Write the approval path. `given` holds the approvals that still stand, by person."""
    left = budget_left(conn, requester.department, now.year)
    path = rules.approval_path(total, left, requester, people(conn))
    for position, stage in enumerate(path, 1):
        old = (given or {}).get(stage.person.id)
        kept = (old["decision"], old["comment"], old["decided_by"], old["decided_at"]) if old else (None,) * 4
        conn.execute(
            "INSERT INTO stages (request_id, round, position, level, person_id, decision, comment,"
            " decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (request_id, number, position, stage.level, stage.person.id, *kept),
        )


def _close(conn, request_id, person, result, now) -> None:
    """End the round. An approved request receives its order number in the same transaction."""
    moment = now.isoformat(" ", "minutes")
    number = _next_order_number(conn, now.year) if result == "approved" else None
    conn.execute(
        "UPDATE requests SET status = ?, since = ?, closed_at = ?, order_number = ? WHERE id = ?",
        (result, moment, None if result == "returned" else moment, number, request_id),
    )
    if number:
        _note(conn, request_id, now, person, "ordered", number)


def _next_order_number(conn, year: int) -> str:
    last = conn.execute(
        "INSERT INTO order_numbers (year, last) VALUES (?, 1)"
        " ON CONFLICT (year) DO UPDATE SET last = last + 1 RETURNING last",
        (year,),
    ).fetchone()[0]
    return f"PO-{year}-{last:04d}"


def _note(conn, request_id, now, person, action, comment="") -> None:
    conn.execute(
        "INSERT INTO history (request_id, at, person_id, action, comment) VALUES (?, ?, ?, ?, ?)",
        (request_id, now.isoformat(" ", "minutes"), person.id, action, comment),
    )
