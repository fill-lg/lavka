"""Small real-HTTP client shared by the retail acceptance tests."""

import json
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import test_http


class RetailServer(unittest.TestCase):
    start = test_http.HttpTest.start
    stop = test_http.HttpTest.stop
    setUp = test_http.HttpTest.setUp
    rev = 0

    def request(
        self, data=None, *, method="POST", headers=None, path="/api/retail/workflow"
    ):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        req = Request(
            self.url + path,
            data,
            {"Content-Type": "application/json", **(headers or {})},
            method=method,
        )
        try:
            response = urlopen(req, timeout=12)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.load(response)

    def send(self, action, status=200, **fields):
        code, result = self.request({"action": action, "revision": self.rev, **fields})
        self.assertEqual(code, status, result.get("error"))
        if code == 200:
            self.rev = result["revision"]
        else:
            self.assertIn("code", result)
        return result

    def approve_supplier(
        self, name="Снежная линия", state="approved", until="2099-12-31"
    ):
        return self.send(
            "agreement",
            agreement=dict(
                name=name,
                state=state,
                terms="Все SKU поставщика",
                until=until,
                proof="Тестовый протокол",
            ),
        )

    def publish(self, sku="W00"):
        for action in ("generate", "check", "approve", "publish"):
            result = self.send(action, sku=sku)
        return result
