"""The application as people use it: every test goes through the real pages."""
import re
import sqlite3
import string
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import app
import demo
import purchases
from tests.client import Client
from texts import TEXTS

NOW = datetime(2026, 12, 23, 10, 0)
SALMA, DRISS, OMAR, HIND, LUCAS = 1, 2, 4, 5, 6
PDF = demo.sample_pdf(["Quote"]) + bytes(range(256)) + b"\r\n\n\r"


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = Path(folder.name) / "test.db"
        self.db = purchases.connect(self.database)
        self.addCleanup(self.db.close)
        purchases.create_tables(self.db)
        with purchases.transaction(self.db):
            for person in demo.PEOPLE:
                self.db.execute("INSERT INTO people VALUES (?, ?, ?, ?, NULL, NULL)", person[:4])
            for department, amount in demo.BUDGETS.items():
                self.db.execute("INSERT INTO budgets VALUES (?, 2026, ?)", (department, amount))
        self.app = app.make_app(self.database, b"secret for the tests", lambda: NOW)

    def visit(self, person: int) -> Client:
        client = Client(self.app)
        client.get("/?lang=en")
        client.post("/be", {"person": person})
        client.get("/")
        return client

    def send(self, client, url="/new", price="120", quantity="2", supplier="Lamorane", title="Blades", quote=None):
        """Fill the form of a request as a browser does, with its attachment."""
        client.get(url)
        fields = {"title": title, "supplier": supplier, "reason": "Stock is low", "needed_by": "2027-01-15",
                  "label": "Blade", "quantity": quantity, "price": price, "_csrf": client.csrf}
        body = b"".join(
            f'--XX\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()
        )
        if quote:
            head = f'--XX\r\nContent-Disposition: form-data; name="quote"; filename="{quote[0]}"\r\n'
            body += head.encode() + b"Content-Type: application/octet-stream\r\n\r\n" + quote[1] + b"\r\n"
        return client.request("POST", url, body + b"--XX--\r\n", CONTENT_TYPE="multipart/form-data; boundary=XX")

    def decide(self, person, request_id, decision="approve", comment="", stage=None):
        client = self.visit(person)
        page = client.get(f"/requests/{request_id}")
        found = re.search(r'name="stage" value="(\d+)"', page.text)
        stage = stage or (found[1] if found else "0")
        return client.post(f"/requests/{request_id}/decide",
                           {"stage": stage, "decision": decision, "comment": comment})

    def visit_after(self, page) -> str:
        """The page shown after a redirection, with its message."""
        client = Client(self.app)
        client.cookie = page.headers["Set-Cookie"].split(";")[0]
        return client.get(page.location).text

    def row(self, request_id=1):
        return purchases.get(self.db, request_id)

    # ---- the normal life of a request

    def test_from_the_request_to_the_order(self):
        page = self.send(self.visit(SALMA), price="3,000.50", quote=("quote.pdf", PDF))
        self.assertEqual(page.location, "/requests/1")
        self.assertEqual(self.row()["total"], 6_001_00)
        for person in (DRISS, OMAR, HIND):
            self.assertIsNone(self.row()["order_number"])
            self.decide(person, 1)
        self.assertEqual((self.row()["status"], self.row()["order_number"]), ("approved", "PO-2026-0001"))
        order = self.visit(SALMA).get("/orders/PO-2026-0001")
        self.assertIn("Driss Amrani, Omar Belkadi, Hind Tazi", order.text)
        actions = [line["action"] for line in purchases.history(self.db, 1)]
        self.assertEqual(actions, ["created", "approved", "approved", "approved", "ordered"])

    def test_the_attached_quote_comes_back_unchanged(self):
        self.send(self.visit(SALMA), price="400", quote=("C:\\Quotes\\quote.pdf", PDF))
        page = self.visit(DRISS).get("/requests/1/quote")
        self.assertEqual(page.body, PDF)
        self.assertTrue(page.headers["Content-Disposition"].startswith("attachment"))

    def test_sending_back_needs_an_explanation(self):
        self.send(self.visit(SALMA))
        page = self.decide(DRISS, 1, "return")
        self.assertEqual(page.status, 422)
        self.assertIn("Explain in a few words", page.text)
        self.decide(DRISS, 1, "return", "Which size?")
        self.assertEqual(self.row()["status"], "returned")

    def test_approvals_stand_when_the_price_goes_down(self):
        self.send(self.visit(SALMA), price="450", quote=("q.pdf", PDF))
        self.decide(DRISS, 1)
        self.decide(OMAR, 1, "return", "Ask for a discount")
        self.send(self.visit(SALMA), "/requests/1/correct", price="400")
        waiting = purchases.current_stage(self.db, self.row())
        self.assertEqual((self.row()["status"], waiting["person_id"]), ("pending", OMAR))

    def test_everything_starts_again_when_the_price_goes_up(self):
        self.send(self.visit(SALMA), price="450", quote=("q.pdf", PDF))
        self.decide(DRISS, 1)
        self.decide(OMAR, 1, "return", "Is transport included?")
        self.send(self.visit(SALMA), "/requests/1/correct", price="470")
        self.assertEqual(purchases.current_stage(self.db, self.row())["person_id"], DRISS)

    def test_a_correction_can_remove_the_need_for_more_approvals(self):
        self.send(self.visit(SALMA), price="300", quote=("q.pdf", PDF))
        self.decide(DRISS, 1)
        self.decide(OMAR, 1, "return", "One is enough")
        self.send(self.visit(SALMA), "/requests/1/correct", price="300", quantity="1")
        self.assertEqual((self.row()["status"], self.row()["order_number"]), ("approved", "PO-2026-0001"))

    def test_the_path_is_shown_while_typing(self):
        page = self.visit(SALMA).get("/path?quantity=2&price=3000&quantity=1&price=")
        self.assertIn("€6,000.00", page.text)
        self.assertEqual(re.findall(r"<strong>([^<]+)", page.text),
                         ["Driss Amrani", "Omar Belkadi", "Hind Tazi", "Purchase order"])

    # ---- what must not happen

    def test_only_the_right_person_decides(self):
        self.send(self.visit(SALMA))
        stage = purchases.current_stage(self.db, self.row())["id"]
        for person in (SALMA, LUCAS, HIND):
            self.decide(person, 1, stage=stage)
            self.assertEqual(self.row()["status"], "pending")

    def test_a_double_click_counts_once(self):
        self.send(self.visit(SALMA), price="300", quote=("q.pdf", PDF))
        stage = purchases.current_stage(self.db, self.row())["id"]
        self.decide(DRISS, 1, stage=stage)
        self.decide(DRISS, 1, stage=stage)
        actions = [line["action"] for line in purchases.history(self.db, 1)]
        self.assertEqual(actions, ["created", "approved"])

    def test_an_old_page_cannot_decide_on_a_later_stage(self):
        self.send(self.visit(SALMA))
        stage = purchases.current_stage(self.db, self.row())["id"]
        page = self.decide(DRISS, 1, stage=stage + 1)
        self.assertEqual((page.status, self.row()["status"]), (303, "pending"))
        self.assertIn("has moved on", self.visit_after(page))

    def test_decisions_at_the_same_second(self):
        for _ in range(6):
            self.send(self.visit(SALMA))
        stages = {n: purchases.current_stage(self.db, self.row(n))["id"] for n in range(1, 7)}
        threads = [threading.Thread(target=self.decide, args=(DRISS, n, "approve", "", stages[n]))
                   for n in stages for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        numbers = sorted(self.row(n)["order_number"] for n in stages)
        self.assertEqual(numbers, [f"PO-2026-{n:04d}" for n in range(1, 7)])

    def test_a_decision_taken_while_the_board_is_being_drawn(self):
        self.send(self.visit(SALMA))
        reader, real, waiting = self.visit(HIND), purchases.holder, [threading.Thread(target=self.decide, args=(DRISS, 1))]
        decision = waiting[0]

        def slow(*values):
            if waiting:
                waiting.pop().start()
                decision.join(0.3)
            return real(*values)

        with mock.patch.object(purchases, "holder", slow):
            page = reader.get("/")
        decision.join()
        self.assertEqual((page.status, "Blades" in page.text), (200, True), "the page shows the moment when it was asked for")
        self.assertEqual(self.row()["status"], "approved")

    def test_the_history_cannot_be_rewritten(self):
        self.send(self.visit(SALMA))
        for order in ("UPDATE history SET person_id = 5", "DELETE FROM history"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(order)

    def test_a_quote_is_required_above_the_limit(self):
        page = self.send(self.visit(SALMA), price="250.01")
        self.assertEqual(page.status, 422)
        self.assertIn("A quote is required", page.text)
        page = self.send(self.visit(SALMA), quote=("quote.pdf", b"<script>alert(1)</script>"))
        self.assertIn("Only a PDF", page.text)

    def test_a_form_from_another_site_is_refused(self):
        client = self.visit(DRISS)
        self.assertEqual(client.post("/be", {"person": HIND}, token=False).status, 403)

    def test_typed_text_never_becomes_code(self):
        self.send(self.visit(SALMA), title="<script>alert(1)</script>")
        self.send(self.visit(SALMA), title="=HYPERLINK(1)")
        page = self.visit(DRISS).get("/requests/1").text
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;alert", page)
        self.decide(DRISS, 2)
        self.assertIn("'=HYPERLINK(1)", self.visit(SALMA).get("/done.csv").text)

    def test_wrong_addresses(self):
        client = self.visit(SALMA)
        for url in ("/requests/99", "/orders/PO-1", "/nothing", "/static/../app.py", "/requests/x"):
            self.assertEqual(client.get(url).status, 404, url)
        self.assertEqual(client.request("POST", "/done").status, 405)

    # ---- the demonstration and the languages

    def test_every_page_in_both_languages(self):
        for language in ("en", "fr"):
            path = self.database.with_name(language + ".db")
            app.open_database(path, date(2026, 12, 23), language)
            client = Client(app.make_app(path, b"x", lambda: NOW))
            client.get("/?lang=" + language)
            pages = ["/", "/new", "/done", "/orders/PO-2026-0001", "/requests/8"]
            for url in pages + [f"/requests/{n}" for n in range(1, len(demo.REQUESTS) + 1)]:
                page = client.get(url)
                self.assertEqual(page.status, 200, url)
                self.assertIn(f'<html lang="{language}">', page.text)
            db = purchases.connect(path)
            reminder = app.reminders(db, date(2026, 12, 23), language)[0]
            db.close()
            self.assertIn({"en": "waiting for you", "fr": "en attente chez vous"}[language], reminder)

    def test_a_first_start_that_is_interrupted_starts_again_from_nothing(self):
        path = self.database.with_name("new.db")
        with mock.patch("demo.sample_pdf", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            app.open_database(path, date(2026, 12, 23))
        app.open_database(path, date(2026, 12, 23))
        with closing(purchases.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM requests").fetchone()[0], len(demo.REQUESTS))

    def test_both_languages_use_the_same_values(self):
        for key, (english, french) in TEXTS.items():
            fields = [sorted(f for _, f, _, _ in string.Formatter().parse(text) if f) for text in (english, french)]
            self.assertEqual(*fields, key)


class Amounts(unittest.TestCase):
    def test_amounts_as_people_type_them(self):
        for text, cents in {"12": 1200, "12.5": 1250, "12,50": 1250, "1 240,50 €": 124050, "1,240.50": 124050,
                            "1.240,50": 124050, "1,240": 124000, "1\u202f240": 124000, "0.05": 5}.items():
            self.assertEqual(purchases.read_amount(text), cents, text)
        for text in ("", "abc", "-5", "1.2.3", "12.345,6,7", "1e3"):
            self.assertIsNone(purchases.read_amount(text), text)


if __name__ == "__main__":
    unittest.main()
