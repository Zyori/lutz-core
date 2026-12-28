import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

from lutz_core import jobs, protocol
from lutz_core.tools import Tools
from lutz_core.transport import read_url
from lutz_core.workspace import Workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workspace = Workspace(self.home)
        self.tools = Tools(self.workspace)

    def test_non_http_requests_never_reach_the_opener(self):
        with patch("lutz_core.transport.build_opener") as opener:
            for url in ("file:///example", "data:,example", "ftp://example.org/"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    read_url(Request(url), timeout=1, limit=32)
            opener.assert_not_called()

    def test_demo_reopens_without_changing_real_records(self):
        demo = Workspace(self.home / "demo")
        demo.demo()
        demo.demo()
        self.assertEqual(demo.records("study")["total"], 3)
        self.assertEqual(len(demo.records("collection")["items"]), 1)
        self.assertEqual(self.workspace.records("study")["total"], 0)
        self.assertFalse(self.workspace.records("collection")["items"])

    def test_section_switch_applies_to_open_mcp_session(self):
        self.workspace.demo()
        self.workspace.toggle("collection", False)
        self.assertNotIn("collection", Workspace(self.home).dashboard())
        names = [t["name"] for t in self.tools.definitions()]
        self.assertNotIn("lutz_collection", names)
        with self.assertRaises(ValueError):
            self.tools.call("lutz_collection", {})
        with self.assertRaises(ValueError):
            self.tools.call("lutz_context", {"section": "collection"})
        with self.assertRaises(ValueError):
            self.workspace.change("collection.group", {"label": "Test"})
        self.workspace.toggle("collection", True)
        self.assertEqual(len(self.tools.call("lutz_collection", {})["items"]), 1)

    def study_proposal(self):
        w = self.workspace
        w.demo()
        for _ in range(2):
            item = w.records("study")["lesson"]
            w.change("study.answer", {"lesson": item["number"], "card_id": item["card_id"], "answer": "0"})
        (proposal,) = w.dashboard()["review"]
        return proposal

    def test_dismissed_note_leaves_the_dashboard(self):
        proposal = self.study_proposal()
        self.workspace.change("study.review", {"id": proposal["id"], "status": "dismissed"})
        self.assertEqual(Workspace(self.home).dashboard()["review"], [])
        self.assertFalse(self.workspace.context("study")["approved"])

    def test_memory_needs_approval_and_disappears_on_revocation(self):
        w = self.workspace
        proposal = self.study_proposal()
        (w.notes / "study.md").write_text("Short examples.")
        (w.notes / "wallets.md").write_text("Other notes.")
        before = w.context("study")
        self.assertIn("Short examples.", before["notes"])
        self.assertNotIn("Other notes.", before["notes"])
        self.assertFalse(before["approved"])
        w.change("study.review", {"id": proposal["id"], "status": "accepted"})
        self.assertIn(proposal["lesson"], Workspace(self.home).context("study")["approved"])
        self.assertEqual(w.dashboard()["review"][0]["status"], "accepted")
        self.assertFalse(w.context("jobs")["approved"])
        w.change("study.review", {"id": proposal["id"], "status": "revoked"})
        self.assertFalse(w.context("study")["approved"])
        self.assertEqual(Workspace(self.home).dashboard()["review"], [])

    def test_jobs_filter_locally_and_skip_unlisted_positions(self):
        row = {
            "id": 1,
            "title": "Art director",
            "location": "Paris",
            "isRemote": True,
            "jobUrl": "https://example.org/art",
        }
        opener = self.enterContext(patch("lutz_core.transport.build_opener")).return_value
        response = opener.open.return_value.__enter__.return_value
        with patch.object(jobs, "MAX_BYTES", 3), self.assertRaisesRegex(ValueError, "size limit"):
            response.read.return_value = b"abcd"
            jobs.fetch("studio")
        response.read.assert_called_once_with(4)
        response.read.return_value = json.dumps({"jobs": [row, dict(row, isListed=False)]}).encode()
        result = jobs.search("ashby/studio", "director", "remote")
        self.assertEqual(result["matches"], 1)
        self.assertEqual(jobs.search("studio", "designer")["matches"], 0)
        response.read.return_value = json.dumps({"jobs": [
            None, {"title": None}, dict(row, location=None, secondaryLocations=None),
            dict(row, location={"name": None}, secondaryLocations=[None, {"location": "Paris"}]),
        ]}).encode()
        self.assertEqual(jobs.search("studio", "director", "remote")["matches"], 2)
        self.assertEqual(jobs.search("studio", "director", "paris")["matches"], 1)
        with self.assertRaises(ValueError):
            jobs.search("https://example.org", "engineer")
        with self.assertRaises(ValueError):
            jobs.details(dict(row, jobUrl="javascript:alert(1)"))

    def test_mcp_sends_only_requested_records(self):
        self.workspace.demo()
        request = {"id": 1, "method": "tools/call", "params": {"name": "lutz_study"}}
        reply = protocol.handle_rpc_message(
            request, self.tools, tools=self.tools.definitions(), name="lutz-core", version="test"
        )
        result = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(result["due"], 3)
        self.assertNotIn("answer", result["lesson"])
        self.assertNotIn("collection", result)
        with self.assertRaises(ValueError):
            self.tools.call("study.answer", {})
