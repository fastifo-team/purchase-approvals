"""Purchase approvals, from the request to the purchase order.

    python3 app.py              start, then open http://127.0.0.1:8000
    python3 app.py --lang fr    the same, with the invented company in French
    python3 app.py remind       print a reminder for everyone who is late to decide
"""
from __future__ import annotations

import argparse
import csv
import io
import statistics
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import demo
import i18n
import pages
import purchases
import rules
import web
from texts import TEXTS

HERE = Path(__file__).resolve().parent


def make_app(database: Path, secret: bytes, clock: Callable[[], datetime] = datetime.now) -> web.App:
    """Build the application. The tests give it an empty database and a clock that does not move."""
    app = web.App(secret, HERE / "static")

    def visit(req: web.Request, conn) -> pages.Context:
        # In this demonstration you can be anyone. A real installation signs people in.
        people = purchases.people(conn)
        me = people.get(req.session.get("person"), people[2])
        return pages.Context(req, conn, i18n.Language(TEXTS, i18n.choose(req)), people, me, clock())

    def page(view: Callable) -> Callable:
        """Give the view a database connection and the visit in progress."""

        def run(req: web.Request, **values):
            conn = purchases.connect(database)
            try:
                if req.method in ("GET", "HEAD"):
                    conn.execute("BEGIN")  # everything on a page is read at the same instant, whatever the others are doing
                ctx = visit(req, conn)
                return view(ctx, **values)
            except purchases.NotAllowed as refusal:
                if refusal.args[0] == "error.unknown":
                    raise web.HTTPError(404, ctx.t("error.unknown")) from None
                req.session["message"] = refusal.args[0]
                return web.redirect(f"/requests/{values['id']}" if "id" in values else "/")
            finally:
                conn.close()

        return run

    def on_error(req: web.Request, status: int, text: str) -> str:
        conn = purchases.connect(database)
        try:
            return pages.error(visit(req, conn), status, text)
        finally:
            conn.close()

    app.on_error = on_error

    @app.get("/")
    @page
    def board(ctx):
        return pages.board(ctx)

    @app.post("/be")
    @page
    def be(ctx):
        chosen = ctx.req.form.get("person", "")
        if chosen.isdigit() and int(chosen) in ctx.people:
            ctx.req.session["person"] = int(chosen)
        return web.redirect("/")

    @app.get("/new")
    @page
    def new(ctx):
        return pages.form_page(ctx, purchases.Draft())

    @app.post("/new")
    @page
    def send(ctx):
        draft = purchases.read_draft(ctx.req.form, ctx.req.lists, ctx.req.files, ctx.today)
        if draft.errors:
            return web.Response(pages.form_page(ctx, draft), 422)
        return web.redirect(f"/requests/{purchases.create(ctx.conn, ctx.me, draft, ctx.now)}")

    @app.get("/path")
    @page
    def path(ctx):
        """The approval path for the lines being typed: the rules live on the server only."""
        total = 0
        lists = web.parse_qs(ctx.req.environ.get("QUERY_STRING", ""), keep_blank_values=True)
        for quantity, price in zip(lists.get("quantity", []), lists.get("price", [])):
            if quantity.isascii() and quantity.isdigit():
                total += int(quantity[:5]) * (purchases.read_amount(price) or 0)
        return pages.path_preview(ctx, total)

    @app.get("/requests/{id:int}")
    @page
    def show(ctx, id):
        return pages.request_page(ctx, purchases.get(ctx.conn, id))

    @app.post("/requests/{id:int}/decide")
    @page
    def decide(ctx, id):
        form = ctx.req.form
        stage = int(form["stage"]) if form.get("stage", "").isdigit() else 0
        comment = form.get("comment", "")
        try:
            purchases.decide(ctx.conn, id, stage, ctx.me, form.get("decision", ""), comment, ctx.now)
        except purchases.NotAllowed as refusal:
            if refusal.args[0] != "error.comment":
                raise
            request = purchases.get(ctx.conn, id)
            return web.Response(pages.request_page(ctx, request, comment, "error.comment"), 422)
        return web.redirect(f"/requests/{id}")

    @app.get("/requests/{id:int}/correct")
    @page
    def correct(ctx, id):
        request = _to_correct(ctx, id)
        lines = [(x["label"], x["quantity"], x["unit_price"]) for x in purchases.lines(ctx.conn, id)]
        draft = purchases.Draft(request["title"], request["supplier"], request["reason"], request["needed_by"], lines)
        return pages.form_page(ctx, draft, request)

    @app.post("/requests/{id:int}/correct")
    @page
    def send_again(ctx, id):
        request = _to_correct(ctx, id)
        has_quote = bool(request["quote_name"])
        draft = purchases.read_draft(ctx.req.form, ctx.req.lists, ctx.req.files, ctx.today, has_quote)
        if draft.errors:
            return web.Response(pages.form_page(ctx, draft, request), 422)
        purchases.resubmit(ctx.conn, id, ctx.me, draft, ctx.now)
        return web.redirect(f"/requests/{id}")

    @app.post("/requests/{id:int}/cancel")
    @page
    def cancel(ctx, id):
        purchases.cancel(ctx.conn, id, ctx.me, ctx.now)
        return web.redirect(f"/requests/{id}")

    @app.get("/requests/{id:int}/quote")
    @page
    def quote(ctx, id):
        request = purchases.get(ctx.conn, id)
        if not request["quote_name"]:
            raise web.HTTPError(404)
        # Always a download, never displayed: a file sent by someone else stays a file.
        name = f"quote-{id:04d}{Path(request['quote_name']).suffix.lower()}"
        headers = [("Content-Disposition", f'attachment; filename="{name}"')]
        return web.Response(request["quote"], 200, "application/octet-stream", headers)

    @app.get("/done")
    @page
    def done(ctx):
        requests = purchases.closed_requests(ctx.conn, 200)
        waits = [
            rules.working_days(date.fromisoformat(r["created_at"][:10]), date.fromisoformat(r["closed_at"][:10]))
            for r in requests if r["status"] == "approved"
        ]
        return pages.done_page(ctx, requests, statistics.median_high(waits) if waits else None)

    @app.get("/done.csv")
    @page
    def export(ctx):
        file = io.StringIO()
        writer = csv.writer(file, delimiter=";" if ctx.t.code == "fr" else ",")
        columns = ("form.name", "request.by", "request.supplier", "request.amount", "done.date", "done.order")
        writer.writerow([ctx.t(key) for key in columns])
        for r in purchases.closed_requests(ctx.conn):
            amount = f"{r['total'] / 100:.2f}"
            cells = [r["title"], ctx.people[r["requester_id"]].name, r["supplier"],
                     amount.replace(".", ",") if ctx.t.code == "fr" else amount,
                     r["closed_at"][:10], r["order_number"] or ctx.t("status." + r["status"])]
            writer.writerow([_plain_cell(cell) for cell in cells])
        headers = [("Content-Disposition", 'attachment; filename="purchases.csv"')]
        return web.Response("\ufeff" + file.getvalue(), 200, "text/csv; charset=utf-8", headers)

    @app.get("/orders/{number}")
    @page
    def order(ctx, number):
        row = ctx.conn.execute("SELECT * FROM requests WHERE order_number = ?", (number,)).fetchone()
        if row is None:
            raise web.HTTPError(404)
        return pages.order_page(ctx, row)

    return app


def _to_correct(ctx, request_id: int):
    request = purchases.get(ctx.conn, request_id)
    if request["status"] != "returned" or request["requester_id"] != ctx.me.id:
        raise purchases.NotAllowed("error.moved")
    return request


def _plain_cell(text: str) -> str:
    """A cell that starts with = + - or @ would run as a formula when the file is opened."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def reminders(conn, today: date, language: str) -> list[str]:
    """One line per person who has kept a request for too long."""
    t = i18n.Language(TEXTS, language)
    people = purchases.people(conn)
    waiting: dict[str, list[int]] = {}
    for request in purchases.open_requests(conn):
        since = date.fromisoformat(request["since"][:10])
        if rules.is_late(since, today):
            name = purchases.holder(conn, request, people, today).name
            waiting.setdefault(name, []).append(rules.working_days(since, today))
    return [
        t("remind.line", name=name, n=t.count("n.request", len(days)), oldest=t.count("n.day", max(days)))
        for name, days in sorted(waiting.items(), key=lambda item: -max(item[1]))
    ]


def open_database(path: Path, today: date, language: str = "en") -> None:
    """Create the tables, and the invented company the first time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(purchases.connect(path)) as conn:
        purchases.create_tables(conn)
        with purchases.transaction(conn):  # interrupted in the middle, it starts again from nothing
            if not purchases.people(conn):
                demo.fill(conn, today, language)


def main() -> None:
    parser = argparse.ArgumentParser(description="Purchase approvals, from the request to the order.")
    parser.add_argument("command", nargs="?", choices=["serve", "remind"], default="serve")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", type=Path, default=HERE / "data", help="folder of the database")
    parser.add_argument("--lang", choices=list(i18n.LANGUAGES), default="en",
                        help="language of the reminders, and of the invented data the first time")
    options = parser.parse_args()
    database = options.data / "purchases.db"
    open_database(database, date.today(), options.lang)
    if options.command == "remind":
        conn = purchases.connect(database)
        print("\n".join(reminders(conn, date.today(), options.lang)) or "Nobody is late.")
        conn.close()
        return
    web.serve(make_app(database, web.load_secret(options.data / "secret.key")), options.port)


if __name__ == "__main__":
    main()
