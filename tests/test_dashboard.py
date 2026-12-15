import json
import re
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from lutz_core.app import handler
from lutz_core.workspace import Workspace


class DashboardTests(unittest.TestCase):
    def test_local_origin_token_and_bad_input(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = Workspace(root)
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), handler(workspace, False)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        host = f"127.0.0.1:{server.server_port}"

        def request(path, body=None, **headers):
            conn = HTTPConnection(host, timeout=3)
            try:
                conn.request("POST" if body else "GET", path, body, headers)
                reply = conn.getresponse()
                return reply.status, reply.read()
            finally:
                conn.close()

        self.assertEqual(request("/", Host="other.invalid")[0], 403)
        self.assertEqual(request("/workspace.sqlite")[0], 404)
        token = re.search(rb'name="lutz" content="(\w+)"', request("/")[1])[1].decode()
        headers = {"Content-Type": "application/json", "Origin": "http://" + host, "X-Lutz": token}
        body = json.dumps(
            {"action": "study.add", "fields": {"topic": "Music", "prompt": "Tempo?", "answer": "Slow"}}
        )
        for name, value in [
            ("X-Lutz", "bad"),
            ("Host", "other.invalid"),
            ("Origin", "https://other.invalid"),
        ]:
            self.assertEqual(request("/api", body, **{**headers, name: value})[0], 403)
        self.assertEqual(workspace.records("study")["total"], 0)
        self.assertEqual(request("/api", "{", **headers)[0], 400)
        self.assertEqual(request("/api", body, **headers)[0], 200)
        self.assertEqual(workspace.records("study")["total"], 1)
