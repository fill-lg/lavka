import json
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import test_http
from retail.orchestrator import run
from retail.intake import dump


class Retail(unittest.TestCase):
    setUp = test_http.HttpTest.setUp
    start = test_http.HttpTest.start
    stop = test_http.HttpTest.stop
    rev = 0

    def send(self, a, status=200, **kw):
        req = Request(
            self.url + "/api/retail/workflow",
            dump(dict(action=a, sku="W00", revision=self.rev, **kw)).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with urlopen(req) as r:
                self.assertEqual(status, r.status)
                d = json.load(r)
                self.rev = d["revision"]
                return d
        except HTTPError as e:
            self.assertEqual(status, e.code)
            self.assertIn("code", json.load(e))

    def deal(self, state="approved", until="2099-01-01"):
        return self.send(
            "agreement",
            agreement=dict(
                name="Снежная линия",
                state=state,
                terms="Все SKU поставщика",
                proof="test",
                until=until,
            ),
        )

    def test_lifecycle(self):
        self.send("demo")
        self.assertEqual(len(self.send("demo")["items"]), 30)
        self.send("generate")
        self.send("check")
        self.send("approve", 400)
        self.send("publish", 400)
        self.deal()
        self.send("check")
        self.send("approve")
        for s in ["pending", "rejected", "expired"]:
            self.deal(s)
            self.send("publish", 400)
        self.deal(until="2001-01-01")
        self.send("publish", 400)
        self.deal()
        self.send("publish")
        self.send("publish")
        self.stop()
        self.start()
        self.assertEqual(
            sum(i["state"] == "published" for i in self.send("read")["items"]), 1
        )
        self.assertTrue(all(i["blocked"] for i in self.deal("rejected")["items"]))

    def test_edit(self):
        self.send("demo")
        self.deal()
        card = self.send("generate")["items"][0]["card"]
        self.rev -= 1
        self.send("check", 409)
        self.send("read")
        self.send("edit", card=dict(card, title=""))
        self.send("check")
        self.send("approve", 400)
        self.send("edit", card=card)
        self.send("check")
        self.send("approve")

    def test_import(self):
        o = self.send("demo")["items"][0]["offer"]
        row = dict(o, sku="';drop table cards;--", name="<img onerror=alert(1)>")
        r = self.send("import", raw=dump([row, row, dict(row, price=10), {}]))
        self.assertEqual(
            [x[1] for x in json.loads(r["imports"][0]["report"])],
            ["Добавлено", "Повтор", "Конфликт", "Ошибка"],
        )
        for bad in ["[", "x" * 256001, [], None]:
            self.send("import", 400, raw=bad)
        self.assertEqual(len(self.send("read")["items"]), 31)

    def test_recovery(self):
        run(self.database, dict(action="demo", revision=0))
        with patch("retail.orchestrator.model", side_effect=TimeoutError):
            d = run(self.database, dict(action="llm", sku="W00", revision=1))
        self.assertEqual(d["items"][0]["state"], "error")
        d = run(self.database, dict(action="generate", sku="W00", revision=2))
        self.assertEqual(d["items"][0]["state"], "draft")

    def test_game(self):
        def play(**kw):
            status, d = test_http.HttpTest.api(self, command=kw)
            self.assertEqual(status, 200)
            return d

        play(action="rule", auto=True, low=5, batch=5)
        before = play(action="sell", item=0)
        self.assertIn("автозаказов 1", str(before))
        before = test_http.HttpTest.api(self)[1]
        play(action="days", days=30)
        self.send("demo")
        self.send("reset", confirm=True)
        self.stop()
        self.start()
        play(action="undo")
        self.assertEqual(test_http.HttpTest.api(self)[1]["stores"], before["stores"])
