"""Existing demo snapshots can be updated without replacing user imports or decisions."""

import json
import sqlite3
from contextlib import closing

from retail.codec import dump
from retail.content import copy_options
from retail.intake import PREVIOUS
from .base import RetailServer


class PriceRefresh(RetailServer):
    def setUp(self):
        super().setUp()
        self.original = json.loads(PREVIOUS.read_text(encoding="utf-8"))

    def seed(self):
        self.send("import", raw=dump(self.original))

    def item(self, sku):
        return self.send("read", view="items", focus=sku)["items"][0]

    def refresh(self):
        return self.send("refresh_demo", confirm=True, view="overview")

    def test_preview_is_read_only_and_update_needs_explicit_confirmation(self):
        self.seed()
        before = self.send("read", view="overview")
        self.assertEqual(len(before["demo_updates"]), 6)
        self.assertEqual(before["demo_updates"][0]["previous"], "")
        self.assertEqual(before["demo_updates"][1]["previous"], 0)
        self.assertEqual(self.send("read", view="overview"), before)
        for params in [
            {},
            {"confirm": 1},
            {"confirm": False},
            {"confirm": "true"},
            {"confirm": True, "raw": "[]"},
            {"confirm": True, "stock": 99},
            {"confirm": True, "sku": "W08"},
        ]:
            self.send("refresh_demo", 400, **params)
        self.send("refresh_demo", 409, confirm=True, revision=0)
        self.assertEqual(self.send("read", view="overview"), before)
        self.assertEqual(self.item("W08")["offer"]["stock"], 0)
        self.assertEqual(self.item("W06")["offer"]["specs"], "")
        self.assertEqual(self.send("read", view="imports")["pagination"]["total"], 1)

    def test_updates_persist_and_repeating_them_does_not_duplicate_offers(self):
        self.seed()
        for supplier in {r["supplier"] for r in self.original}:
            self.approve_supplier(supplier)
        old_score = self.item("W06")["score"]
        self.assertEqual(self.send("read", view="overview")["counts"]["blocked"], 3)
        rev = self.rev
        reply = self.refresh()
        self.assertEqual(self.rev, rev + 1)
        self.assertEqual(reply["demo_updates"], [])
        self.assertEqual(reply["counts"]["blocked"], 0)
        self.assertEqual(reply["counts"]["imported"], 6)
        self.stop()
        self.start()
        self.assertEqual(self.item("W06")["score"], old_score + 5)
        self.assertEqual(self.item("W08")["offer"]["stock"], 12)
        items = self.send("read", view="items", q="/v2", filter="ready")
        self.assertEqual(items["pagination"]["total"], 6)
        self.assertTrue(
            all(not row["issues"] and row["state"] == "new" for row in items["items"])
        )
        audit = self.send("read", view="events", filter="refresh_demo")["events"]
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["revision"], self.rev)
        self.assertIn("W28", audit[0]["result"])
        entry = self.send("read", view="imports", import_id=int(audit[0]["target"]))[
            "detail"
        ]
        self.assertEqual(entry["updated"], 6)
        self.assertEqual(len(json.loads(entry["raw"])), 6)
        self.assertEqual(
            [json.loads(r["previous_offer"]) for r in entry["history"]], self.original
        )
        self.assertEqual(self.refresh()["notice"]["code"], "already_current")
        self.assertEqual(self.rev, rev + 1)
        self.assertEqual(self.send("read", view="imports")["pagination"]["total"], 2)
        self.send("demo")
        self.assertEqual(
            self.send("read", view="imports", filter="issues")["pagination"]["total"], 0
        )
        self.assertEqual(self.send("read", view="overview")["counts"]["imported"], 30)
        self.send("reset", confirm=True)
        self.assertEqual(self.send("read", view="imports")["pagination"]["total"], 0)
        self.assertEqual(self.send("read", view="items")["items"], [])

    def test_foreign_or_modified_rows_cannot_be_replaced(self):
        altered = [
            dict(self.original[0], price=1234),
            dict(self.original[1], supplier="Мой поставщик"),
            dict(self.original[2], source="новый документ"),
            dict(self.original[3], stock=1),
            dict(self.original[4], specs="Цвет — зелёный"),
            self.original[5],
        ]
        self.send("import", raw=dump(altered))
        pre = self.send("read", view="overview")["demo_updates"]
        self.assertEqual([r["sku"] for r in pre], ["W28"])
        self.assertEqual(self.send("demo")["notice"]["code"], "import_issues")
        self.assertEqual(self.item("W28")["offer"]["stock"], 0)
        self.refresh()
        for row in altered[:-1]:
            self.assertEqual(self.item(row["sku"])["offer"], row)
        self.assertEqual(self.item("W28")["offer"]["stock"], 16)
        self.assertEqual(
            self.send("read", view="suppliers", filter="approved")["suppliers"], []
        )

    def test_withdraw_prior_publication_keep_scope_manual_text_and_other_skus(self):
        self.seed()
        self.send("demo")
        self.send(
            "agreement",
            agreement=dict(
                name="Снежная линия",
                state="approved",
                proof="Проверка",
                terms="Выбранные SKU",
                until="2099-12-31",
                skus=["W00", "W06"],
            ),
        )
        self.publish("W00")
        self.send("generate", sku="W06")
        old = self.item("W06")
        selected = copy_options(old["offer"])
        edited = dict(
            old["card"],
            short=selected["short"][1],
            description=selected["description"][1],
        )
        self.send("edit", sku="W06", card=edited)
        for action in ("check", "approve", "publish"):
            self.send(action, sku="W06")
        self.send("generate", sku="W08")
        self.assertEqual(self.send("read", view="store")["pagination"]["total"], 2)
        pre = self.send("read", view="overview")["demo_updates"]
        self.assertEqual(pre[0]["state"], "published")
        after = self.refresh()
        self.assertEqual(after["counts"]["published"], 1)
        self.assertEqual(
            self.send("read", view="store")["items"][0]["card"]["sku"], "W00"
        )
        revised = self.item("W06")
        self.assertEqual(revised["state"], "draft")
        self.assertEqual(revised["card"]["short"], edited["short"])
        self.assertIn("Цвет — синий", revised["card"]["description"])
        self.assertEqual(revised["card"]["warnings"], [])
        self.assertEqual(revised["issues"], [])
        self.assertEqual(self.item("W08")["blocks"], ["scope"])
        self.assertEqual(self.item("W08")["card"]["stock"], 12)
        self.send("publish", 400, sku="W08")
        self.send("publish", 400, sku="W06")
        self.send("approve", 400, sku="W06")
        self.send("check", sku="W06")
        self.send("approve", sku="W06")
        self.send("publish", sku="W06")
        latest = self.send("read", view="imports")["imports"][0]["id"]
        history = self.send("read", view="imports", import_id=latest)["detail"][
            "history"
        ]
        self.assertEqual(history[0]["previous_state"], "published")
        self.assertEqual(json.loads(history[0]["previous_card"]), edited)

    def test_failure_during_refresh_rolls_back_every_row_and_history(self):
        self.seed()
        before = self.send("read", view="overview")
        path = self.database + ".retail.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TRIGGER stop_revision BEFORE UPDATE ON offers WHEN NEW.sku='W26'
                BEGIN SELECT RAISE(ABORT,'test failure'); END""")
        problem = self.send("refresh_demo", 503, confirm=True)
        self.assertEqual(problem["code"], "database")
        self.assertEqual(self.send("read", view="overview"), before)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM offer_history").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM imports").fetchone()[0], 1
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            db.execute("DROP TRIGGER stop_revision")
        self.assertEqual(self.refresh()["demo_updates"], [])

    def test_repeated_identity_preserves_original_priority(self):
        self.seed()
        self.send("import", raw=dump([dict(self.original[0], sku="LATER")]))
        self.approve_supplier()
        self.refresh()
        self.assertFalse(self.item("W06")["blocked"])
        self.assertTrue(self.item("LATER")["duplicate"])
