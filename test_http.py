"""Run the documented server entry point against a private, temporary database."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import queue
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent


class HttpTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = str(Path(directory.name) / 'game.sqlite')
        self.start()

    def start(self):
        self.proc = subprocess.Popen(
            [sys.executable, '-u', 'server.py'], cwd=ROOT,
            env={**os.environ, 'LAVKA_DB': self.database, 'LAVKA_PORT': '0'},
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(self.stop)
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(self.proc.stdout.readline()),
                         daemon=True).start()
        self.url = ready.get(timeout=10).strip()
        self.assertTrue(self.url.startswith('http://127.0.0.1:'))

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        self.proc.stdout.close()

    def api(self, query=None, command=None):
        req = Request(self.url + '/api?' + urlencode(query or {})) if query else Request(self.url + '/api')
        if command is not None:
            req.data = json.dumps(command).encode()
            req.add_header('Content-Type', 'application/json; charset=utf-8')
        try:
            response = urlopen(req, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.load(response)

    def test_api_search_and_validation(self):
        with urlopen(self.url, timeout=5) as home:
            self.assertIn('Лавка', home.read().decode())
        self.assertEqual(self.api(command={'action':'sell','item':0,'revision':0})[0], 200)
        for word, count in [('ХЛЕБ',1), ('хЛеБ',1), ('%',0), ('_',0)]:
            status, state = self.api(query={'q':word})
            self.assertEqual((status, state['totals']['n']), (200, count))
        for command in [{'action':'undo','revision':0}, {'action':'undo','revision':True},
                        {'action':'rule','auto':'false','batch':1,'low':1}]:
            self.assertEqual(self.api(command=command)[0], 400)
        for query in [{'start':2,'end':1}, {'page':-1}]:
            self.assertEqual(self.api(query=query)[0], 400)
        self.assertEqual(self.api()[1]['revision'], 1)

    def test_restart_and_undo(self):
        before = self.api()[1]
        self.assertEqual(self.api(command={'action':'withdraw','qty':90})[0],200)
        self.assertEqual(self.api(command={'action':'deposit','qty':30})[0],200)
        self.stop()
        self.start()
        status, saved = self.api()
        self.assertEqual((status, saved['wallet'], saved['totals']['n']), (200,60,2))
        self.assertEqual(self.api(command={'action':'undo','revision':saved['revision']})[0],200)
        restored = self.api()[1]
        self.assertEqual(restored['stores'][0]['cash'], before['stores'][0]['cash'] - 90)
        self.assertEqual((restored['wallet'], restored['totals']['n'], restored['undo']), (90,1,None))
