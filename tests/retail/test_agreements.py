from retail.codec import dump
from .base import RetailServer


class ScopedAgreement(RetailServer):
    def setUp(self):
        super().setUp()
        self.send("demo")

    def limited(self, skus, status=200):
        return self.send(
            "agreement",
            status,
            agreement={
                "name": "Снежная линия",
                "state": "approved",
                "proof": "Учебная заявка",
                "terms": "Выбранные SKU",
                "until": "2099-12-31",
                "skus": skus,
            },
        )

    def test_only_covered_products_can_be_published(self):
        self.limited(["W00"])
        self.assertEqual(
            self.send("read", view="items", filter="ready")["pagination"]["total"], 1
        )
        self.publish("W00")
        self.send("generate", sku="W01")
        cards = self.send("check", sku="W01", view="cards", focus="W01")
        self.assertIn("scope", cards["items"][0]["blocks"])
        self.assertEqual(cards["items"][0]["state"], "draft")
        self.send("approve", 400, sku="W01")
        self.send("publish", 400, sku="W01")
        self.send("demo")
        self.assertEqual(
            self.send("read", view="suppliers")["suppliers"][0]["skus"], ["W00"]
        )
        self.limited(["W01"])
        self.assertEqual(self.send("read", view="store")["items"], [])
        self.send("check", sku="W01")
        self.send("approve", sku="W01")
        self.limited(["W00"])
        self.send("publish", 400, sku="W01")
        self.approve_supplier()
        self.send("publish", sku="W01")
        self.assertEqual(self.send("read", view="store")["pagination"]["total"], 2)

    def test_invalid_lists_roll_back_and_new_sku_needs_permission(self):
        item = self.limited(["W00"])["items"][0]["offer"]
        for invalid in [
            [],
            None,
            [True],
            "W00",
            ["W00", "W00"],
            ["W10"],
            ["unknown"],
            ["W00"] * 101,
        ]:
            with self.subTest(invalid=invalid):
                self.limited(invalid, 400)
        self.send("import", raw=dump([dict(item, sku="FUTURE", name="Шапка новая")]))
        result = self.send("read", view="items", q="FUTURE")
        self.assertIn("scope", result["items"][0]["blocks"])
        self.assertEqual(
            self.send("read", view="suppliers")["suppliers"][0]["skus"], ["W00"]
        )
        self.send("reset", confirm=True)
        self.send("demo")
        self.assertEqual(
            self.send("read", view="suppliers")["suppliers"][0]["skus"], []
        )

    def test_stock_margin_and_provider_metadata_cannot_bypass_qa(self):
        source = self.approve_supplier()["items"][0]["offer"]
        self.send(
            "import",
            raw=dump(
                [
                    dict(source, name="Скидка", sku="RED", cost=1000),
                    dict(source, name="Нет в наличии", sku="EMPTY", stock=0),
                ]
            ),
        )
        for sku in ("RED", "EMPTY"):
            item = self.send("generate", sku=sku, view="cards", focus=sku)["items"][0]
            self.assertTrue(item["blocked"])
            self.assertIn("price" if sku == "RED" else "stock", item["blocks"])
            if sku == "RED":
                self.assertLess(item["margin"], 0)
            for card in (
                dict(item["card"], state="approved"),
                dict(item["card"], features=[{}]),
                dict(item["card"], price=True),
            ):
                self.send("edit", 400, sku=sku, card=card)
            self.send("check", sku=sku)
            self.send("approve", 400, sku=sku)
            self.send("publish", 400, sku=sku)
        self.assertEqual(self.send("read", view="store")["items"], [])
