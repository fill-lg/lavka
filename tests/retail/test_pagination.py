import json
from unittest.mock import patch

from retail.intake import FIX
from retail.orchestrator import run
from retail import catalog
from .base import RetailServer


def rows(n):
    source = json.loads((FIX / "home.json").read_text(encoding="utf-8"))[0]
    return [
        dict(
            source,
            sku=f"S{i:03d}",
            name=f"Шарф {i:03d}",
            supplier=f"Фирма {i % 13:02d}",
        )
        for i in range(n)
    ]


class Pagination(RetailServer):
    def test_equal_scores_are_stable_and_only_one_page_is_loaded(self):
        raw = json.dumps(rows(113), ensure_ascii=False)
        self.send("import", raw=raw, view="overview")
        seen = []
        for page in range(1, 8):
            reply = self.send("read", view="items", page_size=17, page=page)
            self.assertNotIn("imports", reply)
            self.assertNotIn("events", reply)
            meta = reply["pagination"]
            self.assertEqual(
                (meta["page"], meta["pages"], meta["total"]), (page, 7, 113)
            )
            self.assertEqual(
                (meta["has_previous"], meta["has_next"]), (page > 1, page < 7)
            )
            seen.extend(i["offer"]["sku"] for i in reply["items"])
        self.assertEqual(seen, [r["sku"] for r in rows(113)])
        self.assertEqual(
            self.send("read", view="items", page_size=17, page=8)["items"], []
        )
        with patch("retail.catalog._item", wraps=catalog._item) as decode:
            run(
                self.database + ".retail.sqlite",
                dict(action="read", view="items", page=4, page_size=3),
            )
            self.assertEqual(decode.call_count, 3)
            run(
                self.database + ".retail.sqlite",
                dict(action="generate", sku="S112", revision=1, view="overview"),
            )
            self.assertEqual(decode.call_count, 4)
        snapshot = self.send("read", view="overview")
        self.assertEqual(snapshot["counts"]["imported"], 113)
        self.assertNotIn("items", snapshot)
        self.assertEqual(
            self.send("read", view="cards", page_size=1)["items"][0]["offer"]["sku"],
            "S112",
        )

    def test_literal_search_filters_budget_and_agreement(self):
        self.send("demo")
        self.approve_supplier()

        def total(**kw):
            return self.send("read", view="items", page_size=2, **kw)["pagination"][
                "total"
            ]

        for q, n in [
            ("шАПКа", 3),
            ("сНЕЖНАЯ", 10),
            ("%", 0),
            ("_", 0),
            ("' OR 1=1 --", 0),
        ]:
            self.assertEqual(total(q=q), n)
        self.assertEqual(total(filter="pending"), 20)
        self.assertEqual(total(filter="ready"), 10)
        self.assertEqual(total(filter="blocked"), 20)
        self.assertEqual(total(filter="ready", budget=300), 1)
        self.assertEqual(total(budget=299), 0)
        self.assertEqual(total(supplier="Полюс"), 10)
        self.assertEqual(self.send("read", view="overview")["counts"]["blocked"], 20)
        self.approve_supplier(until="2000-01-01")
        self.assertEqual(total(filter="ready"), 0)
        self.assertEqual(
            self.send("read", view="suppliers", filter="expired")["pagination"][
                "total"
            ],
            1,
        )

    def test_store_filters_before_limit_and_hides_internal_fields(self):
        self.send("demo")
        self.approve_supplier()
        self.approve_supplier("Полюс")
        for sku in ("W00", "W01", "W10"):
            self.publish(sku)
        self.approve_supplier(state="rejected")
        store = self.send("read", view="store", page_size=1)
        self.assertEqual(store["pagination"]["total"], 1)
        self.assertEqual(store["items"][0]["card"]["sku"], "W10")
        for key in ("cost", "supplier", "imports", "events", "offer", "proof", "W00"):
            self.assertNotIn(key, json.dumps(store))
        self.assertEqual(self.send("read", view="overview")["counts"]["published"], 1)
        self.assertEqual(
            self.send("read", view="cards", filter="published")["pagination"]["total"],
            3,
        )

    def test_history_imports_and_events_paginate(self):
        for _ in range(4):
            self.send("demo", view="overview")
        for state in ("pending", "approved", "rejected"):
            self.approve_supplier(state=state)
        self.approve_supplier("Полюс")
        self.send("publish", 400, sku="W00")
        data = self.send("read", view="imports", page=3, page_size=4)
        self.assertEqual(data["pagination"]["total"], 12)
        self.assertEqual([x["id"] for x in data["imports"]], [4, 3, 2, 1])
        self.assertNotIn("raw", data["imports"][0])
        detail = self.send("read", view="imports", import_id=1)["detail"]
        self.assertEqual(detail["raw"], (FIX / "0.csv").read_text(encoding="utf-8"))
        self.assertEqual(len(json.loads(detail["report"])), 10)
        self.send("read", 404, view="imports", import_id=99)
        audit = self.send("read", view="events", filter="error", page=2, page_size=1)
        self.assertEqual(audit["pagination"]["total"], 2)
        self.assertEqual(audit["events"][0]["code"], "blocked")
        history = self.send(
            "read", view="history", supplier="Снежная линия", page_size=1, page=2
        )
        self.assertEqual(history["pagination"]["total"], 3)
        self.assertEqual(
            json.loads(history["events"][0]["result"])["state"], "approved"
        )
        vendors = self.send("read", view="suppliers", q="СЕВЕР", page_size=1)
        self.assertEqual(vendors["suppliers"][0]["name"], "Северный дом")

    def test_invalid_queries_cannot_mutate_data(self):
        for fields in (
            {"view": "unknown"},
            {"page": 0},
            {"page": True},
            {"page": 1.5},
            {"page_size": 0},
            {"page_size": 51},
            {"page": 10**25},
            {"filter": "dropped"},
            {"q": True},
            {"q": "x" * 161},
            {"budget": False},
            {"budget": -1},
            {"budget": 10**25},
            {"focus": []},
            {"supplier": {}},
            {"import_id": 1},
            {"view": "history"},
        ):
            with self.subTest(fields=fields):
                self.send("demo", 400, **fields)
        self.assertEqual(self.send("read", view="overview")["counts"]["imported"], 0)
        self.assertEqual(self.rev, 0)

    def test_new_duplicate_cannot_hide_published_card(self):
        self.send("demo")
        self.approve_supplier()
        item = self.publish()["items"][0]
        duplicate = dict(item["offer"], sku="A00", name="ШАПКА   ЛЁД")
        self.send("import", raw=json.dumps([duplicate]))
        self.send("generate", sku="A00")
        self.send("check", sku="A00")
        self.send("approve", 400, sku="A00")
        catalog = self.send("read", view="store")
        self.assertEqual([i["card"]["sku"] for i in catalog["items"]], ["W00"])
