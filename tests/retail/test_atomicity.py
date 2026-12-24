"""Inject faults between a workflow change and its audit event."""

import sqlite3
from contextlib import closing
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from retail.orchestrator import run
from retail.storage import schema
from .base import RetailServer


class Atomicity(RetailServer):
    def test_publication_requires_a_success_event_in_the_same_commit(self):
        self.send("demo")
        self.approve_supplier()
        for action in ("generate", "check", "approve"):
            self.send(action, sku="W00")
        rev = self.rev
        path = self.database + ".retail.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TRIGGER reject_success BEFORE INSERT ON events
                WHEN NEW.action='publish' AND NEW.level!='error'
                BEGIN SELECT RAISE(ABORT,'fault after card update'); END""")
        denial = self.send("publish", 503, sku="W00")
        self.assertEqual(denial["code"], "database")
        self.assertNotIn("fault", denial["error"])
        self.assertEqual(self.send("read", view="store")["items"], [])
        self.assertEqual(
            self.send("read", view="cards")["items"][0]["state"], "approved"
        )
        self.assertEqual(self.rev, rev)
        with closing(sqlite3.connect(path)) as db:
            db.execute("DROP TRIGGER reject_success")
        self.send("publish", sku="W00")
        duplicate = self.send("publish", sku="W00")
        self.assertEqual(self.rev, rev + 1)
        self.assertEqual(duplicate["notice"]["code"], "already_published")
        self.assertEqual(self.send("read", view="store")["pagination"]["total"], 1)

    def test_expiry_without_an_operator_write_hides_product(self):
        self.send("demo")
        self.approve_supplier(until="2099-12-31")
        self.publish()
        path = self.database + ".retail.sqlite"
        with patch("retail.catalog.date") as clock:
            for day, expected in [(date(2099, 12, 31), 1), (date(2100, 1, 1), 0)]:
                clock.today.return_value = day
                shelf = run(path, dict(action="read", view="store"))
                overview = run(path, dict(action="read", view="overview"))
                self.assertEqual(
                    (len(shelf["items"]), overview["counts"]["published"]),
                    (expected, expected),
                )
                self.assertEqual(self.rev, shelf["revision"])


class Rollback(TestCase):
    def test_failed_migration_rolls_back_ddl_and_revision(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with patch(
                "retail.storage._v4",
                side_effect=sqlite3.OperationalError("simulated failure"),
            ):
                with self.assertRaises(sqlite3.OperationalError):
                    schema(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertFalse(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name='workflow'"
                ).fetchall()
            )
            schema(db)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
