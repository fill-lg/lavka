import json
import os
from email.message import Message
from unittest import TestCase
from unittest.mock import patch
from urllib.request import urlopen

from retail.access import Access
from retail.errors import Problem
from .base import RetailServer


class Sessions(TestCase):
    def test_idle_limit_and_recovery(self):
        access = Access("пароль для проверки")
        with patch("retail.access.monotonic", return_value=10):
            for _ in range(5):
                with self.assertRaises(Problem):
                    access.login("нет")
            with self.assertRaises(Problem) as exc:
                access.login("пароль для проверки")
            self.assertEqual(exc.exception.status, 429)
        with patch("retail.access.monotonic", return_value=71):
            token = access.login("пароль для проверки")
        headers = Message()
        headers["Authorization"] = "Bearer " + token
        with patch("retail.access.monotonic", return_value=2000):
            with self.assertRaises(Problem):
                access.require(headers)

    def test_empty_config_fails_closed(self):
        access = Access("")
        self.assertTrue(access.protected)
        with self.assertRaises(Problem):
            access.login("")


class AccessHTTP(RetailServer):
    def start(self):
        with patch.dict(os.environ, RETAIL_PASSWORD="синтетический пароль проверки"):
            super().start()

    def test_read_write_logout_and_restart(self):
        route = "/api/retail/session"
        key = "синтетический пароль проверки"
        for action in ("read", "demo", "publish", "reset", "agreement", "llm"):
            self.assertEqual(self.request({"action": action, "revision": 0})[0], 401)
        self.assertEqual(
            self.request({"action": "login", "password": "NOCOPY"}, path=route)[0], 401
        )

        def login():
            status, reply = self.request(
                {"action": "login", "password": key}, path=route
            )
            self.assertEqual(status, 200)
            return {"Authorization": "Bearer " + reply["token"]}

        headers = login()
        status, reply = self.request({"action": "demo", "revision": 0}, headers=headers)
        self.assertEqual(
            (status, reply["protected"], reply["revision"]), (200, True, 1)
        )
        raw = json.dumps(reply, ensure_ascii=False)
        for value in (key, "NOCOPY", headers["Authorization"][7:]):
            self.assertNotIn(value, raw)
        self.assertEqual(
            self.request({"action": "logout"}, path=route, headers=headers)[0], 200
        )
        self.assertEqual(self.request({"action": "read"}, headers=headers)[0], 401)
        headers = login()
        self.stop()
        self.start()
        self.assertEqual(self.request({"action": "read"}, headers=headers)[0], 401)
        with urlopen(self.url + "/api") as response:
            self.assertEqual(response.status, 200)
        with urlopen(self.url + "/retail") as response:
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
