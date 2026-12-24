"""Reproduce the six old warnings and errors, then verify the revised offers."""

import json
from unittest import TestCase
from unittest.mock import patch

from evals.run import evaluate, main
from retail.content import template
from retail.intake import PREVIOUS
from .base import RetailServer


def previous():
    return json.loads(PREVIOUS.read_text(encoding="utf-8"))


class ReviewMetrics(TestCase):
    def test_six_revisions_and_frozen_negative_examples(self):
        result = evaluate(False)
        self.assertEqual(len(result["items"]), 30)
        self.assertTrue(all(result["cases"].values()))
        self.assertEqual(result["metrics"]["resolved"], "6/6")
        self.assertFalse(any(row["issues"] for row in result["items"]))
        self.assertEqual(
            {r["sku"]: r["original_check"] for r in result["revisions"]},
            {
                **{sku: ["warning.features"] for sku in ("W06", "W16", "W26")},
                **{sku: ["error.stock"] for sku in ("W08", "W18", "W28")},
            },
        )

    def test_evaluation_fails_on_any_regression(self):
        result = evaluate(False)
        for key in ("manual", "resolved"):
            with self.subTest(key=key):
                row = result["items"][0] if key == "manual" else result["revisions"][0]
                with (
                    patch.dict(row, {key: not row[key]}),
                    patch("sys.argv", ["evals.run"]),
                    patch("evals.run.evaluate", return_value=result),
                    patch("evals.run.report"),
                    patch("builtins.print"),
                    self.assertRaises(SystemExit) as failure,
                ):
                    main()
                self.assertEqual(failure.exception.code, 1)


class DemoReview(RetailServer):
    def test_old_offers_still_warn_or_block_and_reject_fabricated_data(self):
        self.send("import", raw=PREVIOUS.read_text(encoding="utf-8"))
        for supplier in {r["supplier"] for r in previous()}:
            self.approve_supplier(supplier)
        for row in previous():
            sku = row["sku"]
            with self.subTest(sku=sku):
                generated = self.send("generate", sku=sku, view="cards", focus=sku)[
                    "items"
                ][0]
                checked = self.send("check", sku=sku, view="cards", focus=sku)["items"][
                    0
                ]
                if not row["stock"]:
                    self.assertEqual(checked["state"], "draft")
                    self.assertIn("stock", checked["blocks"])
                    self.send("approve", 400, sku=sku)
                    change = {"stock": 1}
                else:
                    self.assertEqual(checked["state"], "review")
                    self.assertEqual(checked["card"]["features"], [])
                    self.assertEqual(
                        [(i["field"], i["level"]) for i in checked["issues"]],
                        [("features", "warning")],
                    )
                    change = {"features": ["Цвет — красный"]}
                self.send("edit", sku=sku, card={**generated["card"], **change})
                self.assertEqual(
                    self.send("check", sku=sku)["notice"]["code"], "qa_failed"
                )
                self.send("approve", 400, sku=sku)
                self.send("publish", 400, sku=sku)
        self.assertEqual(self.send("read", view="store")["items"], [])

    def test_all_current_rows_match_their_sources_and_require_approval(self):
        self.send("demo")
        self.assertEqual(self.send("read", view="overview")["counts"]["blocked"], 30)
        for supplier in {r["supplier"] for r in previous()}:
            self.approve_supplier(supplier)
        catalog = self.send("read", view="items", page_size=50)["items"]
        self.assertEqual(len(catalog), 30)
        for item in catalog:
            self.assertFalse(item["issues"])
            self.assertFalse(item["blocked"])
        for old in previous():
            sku = old["sku"]
            with self.subTest(sku=sku):
                item = self.send("generate", sku=sku, view="cards", focus=sku)["items"][
                    0
                ]
                self.assertEqual(item["state"], "draft")
                self.assertEqual(item["card"], template(item["offer"]))
                self.assertEqual(item["card"]["source"], old["source"] + "/v2")
                self.assertGreater(item["card"]["stock"], 0)
                self.assertTrue(item["card"]["features"])
                self.assertFalse(item["issues"])
                self.send("check", sku=sku)
                self.send("publish", 400, sku=sku)
                self.send("approve", sku=sku)
                self.send("publish", sku=sku)
        self.stop()
        self.start()
        self.assertEqual(self.send("read", view="store")["pagination"]["total"], 6)
