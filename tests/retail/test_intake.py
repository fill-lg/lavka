import json
import sqlite3
import unittest

from retail.codec import dump
from retail.errors import Problem
from retail.intake import FIX, ingest
from retail.storage import schema
from .base import RetailServer


class PriceFiles(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        schema(self.db)
        self.offer = json.loads((FIX / "home.json").read_text(encoding="utf-8"))[0]

    def test_tab_delimited_bom_and_aliases(self):
        header = "Поставщик|Артикул|Наименование|Категория|Бренд|Закупочная цена|РРЦ|Валюта|Наличие|Сезонность|Срок поставки, дней|Ссылка"
        raw = (
            "\ufeff"
            + header.replace("|", "\t")
            + "\r\nСевер\tT1\tШаль\tОдежда\tМороз\t11\t20\tRUB\t5\tзима\t4\tdemo"
        )
        self.assertEqual(ingest(self.db, raw), [[1, "Добавлено", "T1"]])
        self.assertEqual(ingest(self.db, raw), [[1, "Повтор", "T1"]])
        o = json.loads(self.db.execute("SELECT data FROM offers").fetchone()[0])
        self.assertEqual((o["name"], o["price"], o["specs"]), ("Шаль", 20, ""))
        self.assertEqual(
            self.db.execute("SELECT raw FROM imports LIMIT 1").fetchone()[0], raw
        )

    def test_row_errors_do_not_remove_valid_neighbors(self):
        bad = [
            dict(self.offer, **{k: v})
            for k, v in [
                ("supplier", " "),
                ("name", "\x00"),
                ("sku", "a\u202eb"),
                ("source", {}),
                ("cost", None),
                ("price", -1),
                ("cost", 1.3),
                ("stock", True),
                ("stock", "-5"),
                ("days", " 3.2 "),
                ("currency", "EUR"),
                ("specs", "x" * 161),
                ("stock", 10**10),
                ("brand", 11),
            ]
        ]
        raw = (
            "["
            + dump(self.offer)
            + ',{"price":4,"price":5},'
            + dump(bad)[1:-1]
            + ","
            + dump(dict(self.offer, sku="T2", name="Шарф", specs=None))
            + "]"
        )
        result = ingest(self.db, raw)
        self.assertEqual(
            [x[1] for x in result],
            ["Добавлено"] + ["Ошибка"] * (len(bad) + 1) + ["Добавлено"],
        )
        self.assertIn("маржа неизвестна", result[6][2])
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM offers").fetchone()[0], 2
        )

    def test_structural_errors_are_explicit(self):
        csv = (FIX / "0.csv").read_text(encoding="utf-8")
        for raw, code in [
            ("\ufeff\n", "empty_file"),
            ("[]", "empty_file"),
            ("[", "bad_file"),
            ("not,a,price\n1,2,3", "columns"),
            (csv.replace("price;", "ррц;price;"), "duplicate_columns"),
            (csv + '\n"unclosed', "bad_csv"),
            ("А" * 128001, "file_size"),
            (dump([{}] * 501), "row_limit"),
        ]:
            with self.subTest(code=code):
                with self.assertRaises(Problem) as failure:
                    ingest(self.db, raw)
                self.assertEqual(failure.exception.code, code)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM offers").fetchone()[0], 0
        )


class BadCommands(RetailServer):
    def test_malformed_commands_never_change_catalog(self):
        self.send("demo")
        for action in (None, {}, [], "invalid", "/etc/passwd"):
            self.assertEqual(self.request({"action": action, "revision": 1})[0], 400)
        for action, fields in [
            ("read", {"filter": []}),
            ("read", {"view": {}}),
            ("read", {"q": "\x00"}),
            ("reset", {"confirm": "true"}),
            ("publish", {"sku": "W00", "approved": True}),
            ("agreement", {"agreement": {"state": "approved"}}),
            ("edit", {"sku": "W00", "card": []}),
            ("import", {"path": "/etc/passwd"}),
            ("import", {"raw": "file:///etc/passwd"}),
            ("check", {"sku": "';DROP TABLE cards;--"}),
            ("llm", {"confirm": False}),
        ]:
            with self.subTest(action=action, fields=fields):
                self.send(action, 400, **fields)
        for method in ("PATCH", "DELETE", "PUT", "OPTIONS"):
            status, reply = self.request(method=method)
            self.assertEqual((status, reply["code"]), (405, "method"))
        self.assertEqual(self.rev, 1)
        data = self.send("read", view="events", page_size=50, filter="error")
        self.assertEqual(data["pagination"]["total"], 20)
        self.assertEqual(self.rev, 1)
        self.assertNotIn("/etc/passwd", dump(data))
        self.assertEqual(self.send("read", view="overview")["counts"]["imported"], 30)
