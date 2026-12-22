import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from retail.errors import Problem
from retail.intake import FIX
from retail.orchestrator import run
from retail.storage import VERSION, schema
from .base import RetailServer


class Journal(RetailServer):
    def test_denials_persist_without_invalidating_other_clients(self):
        self.send("demo")
        denied = self.send("publish", 400, sku="W00")
        self.assertEqual(denied["code"], "blocked")
        self.send("generate", sku="W00")
        self.assertEqual(self.rev, 2)
        stale = self.send("check", 409, sku="W00", revision=1)
        self.stop()
        self.start()
        result = self.send("read")
        self.assertEqual(self.rev, 2)
        log = {e["id"]: e for e in result["events"]}
        for response, code, status, revision in [
            (denied, "blocked", 400, 1),
            (stale, "stale_revision", 409, 2),
        ]:
            row = log[response["event_id"]]
            self.assertEqual(
                (
                    row["code"],
                    row["status"],
                    row["level"],
                    row["revision"],
                    row["target"],
                ),
                (code, status, "error", revision, "W00"),
            )
            self.assertEqual(row["result"], response["error"])
            self.assertTrue(row["created"])

    def test_protocol_errors_are_redacted(self):
        marker = "PRIVATE_TEST_VALUE"
        cases = [
            (dict(data=b'{"key":"PRIVATE_TEST_VALUE"'), 400, "bad_json"),
            (dict(data=b'{"action":"read","action":"demo"}'), 400, "bad_json"),
            (dict(data=b'{"action":"read","budget":1e9999}'), 400, "bad_json"),
            (dict(data=b'{"action":"read","budget":NaN}'), 400, "bad_json"),
            (dict(data=b'{"action":"read","sku":"\\udc00"}'), 400, "bad_json"),
            (dict(data=b"\xff"), 400, "bad_json"),
            (dict(data={"action": marker, "sku": marker}), 400, "unknown_action"),
            (dict(data={"action": "read", "key": marker}), 400, "unexpected_field"),
            (dict(data={}, headers={"Content-Type": "text/plain"}), 415, "media_type"),
            (
                dict(
                    data={},
                    headers={
                        "Origin": "http://example.invalid",
                        "Authorization": "Bearer " + marker,
                    },
                ),
                403,
                "origin",
            ),
            (dict(data={}, headers={"Host": "localhost:11111"}), 403, "origin"),
            (dict(data={}, headers={"Sec-Fetch-Site": "cross-site"}), 403, "origin"),
            (dict(data={}, path="/api/retail/unknown?" + marker), 404, "route"),
            (dict(method="GET"), 405, "method"),
            (dict(data=b"x" * 600001), 413, "body_limit"),
        ]
        for request, status, code in cases:
            with self.subTest(code=code):
                got, body = self.request(**request)
                self.assertEqual((got, body["code"]), (status, code))
                self.assertNotIn(marker, json.dumps(body))
        response = self.send("read")
        self.assertEqual(self.rev, 0)
        self.assertEqual(len(response["events"]), len(cases))
        self.assertNotIn(marker, json.dumps(response["events"]))

    def test_partial_import_has_report_and_full_failure_rolls_back(self):
        src = json.loads((FIX / "home.json").read_text(encoding="utf-8"))[0]
        self.send("import", raw=json.dumps([{}, src, dict(src, price=2)]))
        denied = self.send(
            "import", 400, raw=json.dumps([dict(src, sku="X")] + [{}] * 500)
        )
        self.assertEqual(denied["code"], "row_limit")
        d = self.send("read")
        self.assertEqual((self.rev, len(d["items"]), len(d["imports"])), (1, 1, 1))
        self.assertEqual(
            [x["code"] for x in d["events"]], ["row_limit", "import_issues"]
        )
        self.assertEqual(d["events"][1]["level"], "warning")

    def test_two_writers_one_revision(self):
        self.send("demo")
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(
                    self.request,
                    [
                        dict(action="generate", sku=sku, revision=1)
                        for sku in ("W00", "W01")
                    ],
                )
            )
        self.assertEqual(sorted(r[0] for r in responses), [200, 409])
        result = self.send("read")
        self.assertEqual(self.rev, 2)
        self.assertEqual(sum(i["state"] == "draft" for i in result["items"]), 1)
        self.assertEqual(
            sum(e["code"] == "stale_revision" for e in result["events"]), 1
        )

    def test_reset_cannot_reuse_old_revision(self):
        self.send("demo")
        self.send("reset", 400, confirm=1)
        self.send("reset", confirm=True)
        self.send("demo", 409, revision=1)
        data = self.send("read")
        self.assertEqual((self.rev, data["items"]), (2, []))
        self.assertEqual([e["action"] for e in data["events"]], ["demo", "reset"])


class Migrations(unittest.TestCase):
    def test_v1_is_preserved_including_revision_and_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v1.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE suppliers(name TEXT PRIMARY KEY, state TEXT DEFAULT 'new',
                    terms TEXT DEFAULT '', until_date TEXT DEFAULT '', proof TEXT DEFAULT '');
                    CREATE TABLE offers(sku TEXT PRIMARY KEY, data TEXT NOT NULL);
                    CREATE TABLE imports(raw TEXT, report TEXT);
                    CREATE TABLE cards(sku TEXT PRIMARY KEY, state TEXT, data TEXT, issues TEXT);
                    CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                                        action TEXT, target TEXT, result TEXT);
                    PRAGMA user_version=1;
                """)
                from retail.content import template

                offer = json.loads((FIX / "home.json").read_text(encoding="utf-8"))[0]
                supplier = offer["supplier"]
                db.execute(
                    "INSERT INTO suppliers VALUES(?,?,?,?,?)",
                    (supplier, "approved", "Все SKU поставщика", "2099-01-01", "test"),
                )
                db.execute(
                    "INSERT INTO offers VALUES(?,?)", (offer["sku"], json.dumps(offer))
                )
                db.execute(
                    "INSERT INTO imports VALUES(?,?)",
                    (json.dumps([offer]), json.dumps([[1, "Добавлено", offer["sku"]]])),
                )
                db.execute(
                    "INSERT INTO cards VALUES(?,?,?,?)",
                    (offer["sku"], "published", json.dumps(template(offer)), "[]"),
                )
                db.execute(
                    "INSERT INTO events(id,action,target,result) VALUES(7,'agreement','',?)",
                    (json.dumps(dict(name=supplier)),),
                )
                db.commit()
            data = run(path, {"action": "read"})
            self.assertEqual(data["revision"], 7)
            self.assertEqual(data["items"][0]["state"], "published")
            self.assertFalse(data["items"][0]["blocked"])
            self.assertEqual(data["events"][0]["target"], supplier)
            self.assertEqual(len(data["imports"]), 1)
            self.assertEqual(data, run(path, {"action": "read"}))
            self.assertEqual(
                run(path, {"action": "demo", "revision": 7})["revision"], 8
            )
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(
                    db.execute("PRAGMA user_version").fetchone()[0], VERSION
                )
                self.assertEqual(
                    db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )

    def test_newer_schema_is_not_downgraded(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("PRAGMA user_version=999")
            with self.assertRaises(Problem):
                schema(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 999)
