import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from lutz_core.tools import Tools
from lutz_core.workspace import Workspace


class StandardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workspace = Workspace(self.root)
        self.tools = Tools(self.workspace)

    def save(self, text, revision="", section="engineering"):
        return self.workspace.change(section + ".standard", {"text": text, "revision": revision})

    def notes(self, section):
        return self.tools.call("lutz_context", {"section": section})["notes"]

    def test_each_standard_is_opt_in_and_follows_its_section(self):
        self.assertFalse(self.workspace.dashboard()["standards"]["engineering"]["text"])
        self.assertNotIn("standards/", self.notes("engineering"))
        for section in ("engineering", "design", "study", "jobs", "collection", "wallets"):
            self.save(f"Rules for {section}", section=section)
            self.assertIn(f"Rules for {section}", self.notes(section))
        self.assertNotIn("Rules for design", self.notes("engineering"))
        self.assertNotIn("Rules for engineering", self.notes("study"))
        self.assertNotIn("Rules for engineering", Workspace(self.root / "demo").context("engineering")["notes"])
        self.workspace.toggle("engineering", False)
        self.assertNotIn("engineering", self.workspace.dashboard()["standards"])
        with self.assertRaises(ValueError):
            self.notes("engineering")
        with self.assertRaises(ValueError):
            self.save("Hidden")
        self.workspace.toggle("engineering", True)
        self.assertIn("Rules for engineering", Workspace(self.root).context("engineering")["notes"])
        with self.assertRaises(ValueError):
            self.tools.call("engineering.standard", {"text": "MCP write"})

    def test_manual_edits_retries_and_failed_replacement(self):
        self.save("Run tests.")
        self.save("Run tests.")
        rev = self.workspace.dashboard()["standards"]["engineering"]["revision"]
        path = self.root / "standards" / "engineering.md"
        path.write_text("Run the integration suite.")
        self.assertIn("Run the integration suite.", self.notes("engineering"))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.save("Old tab", rev)
        rev = self.workspace.dashboard()["standards"]["engineering"]["revision"]
        with patch("os.replace", side_effect=OSError), self.assertRaises(ValueError):
            self.save("New version", rev)
        self.assertEqual(path.read_text(), "Run the integration suite.")
        self.assertEqual(list(path.parent.iterdir()), [path])
        self.save("New version", rev)
        self.assertIn("New version", self.notes("engineering"))

    def test_two_first_saves_cannot_overwrite_each_other(self):
        def attempt(text):
            try:
                self.save(text)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt, ["First", "Second"])), 1)

    def test_invalid_input_and_external_files(self):
        for value in ("  ", "a" * 12001, "a\x00b", None):
            with self.assertRaises(ValueError):
                self.save(value)
        with self.assertRaises(ValueError):
            self.save("Anywhere", section="../outside")
        folder = self.root / "standards"
        folder.mkdir(exist_ok=True)
        path = folder / "design.md"
        path.symlink_to(self.workspace.guide)
        self.assertIn("error", self.workspace.dashboard()["standards"]["design"])
        with self.assertRaises(ValueError):
            self.notes("design")
        with self.assertRaises(ValueError):
            self.save("Replace", section="design")
        self.assertIn("study", self.workspace.dashboard())
