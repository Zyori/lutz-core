import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from lutz_core.recommendations import record
from lutz_core.tools import Tools
from lutz_core.workspace import Workspace


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workspace = Workspace(self.root)
        self.db = self.workspace.db
        self.call = dict(section="study", subject="practice", stance="Repeat the lesson", confidence="medium",
                         evidence="Two missed answers", counter_case="A typo", reconsider_if="A clean attempt")

    def test_context_is_bounded_separate_and_read_only(self):
        with patch("lutz_core.recommendations.utcnow_iso", return_value="2000-01-01T00:00:00+00:00"):
            old = record(self.db, **self.call)
        for i in range(4):
            record(self.db, **dict(self.call, subject=str(i)))
        tools = Tools(Workspace(self.root))
        context = tools.call("lutz_context", {"section": "study"})
        self.assertEqual([r["subject"] for r in context["recommendations"]], ["3", "2", "1"])
        self.assertNotIn("evidence", context["recommendations"][0])
        self.assertFalse(context["approved"])
        self.assertNotIn(old["stance"], context["notes"])
        lookup = dict(section="study", subject="practice")
        self.assertEqual(tools.call("lutz_context", lookup)["recommendations"], [old])
        self.assertFalse(self.workspace.context("jobs", "practice")["recommendations"])
        with self.assertRaises(ValueError):
            tools.call("lutz_record_recommendation", self.call)
        self.workspace.toggle("study", False)
        with self.assertRaises(ValueError):
            tools.call("lutz_context", lookup)

    def test_pressure_is_not_a_reason_and_stale_revisions_cannot_fork(self):
        first = record(self.db, **self.call)
        change = dict(self.call, stance="Advance", previous_id=first["id"], change_kind="evidence",
                      change_reason="Recall improved")
        for updates in [{}, {"previous_id": None}, {"subject": "other"}, {"section": "jobs"},
                        {"change_kind": "pressure"}, {"change_reason": " "}, {"counter_case": "Advance"}]:
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                record(self.db, **(change | updates))
        second = record(self.db, **dict(change, evidence="Two correct responses"))
        with self.assertRaises(ValueError):
            record(self.db, **dict(change, evidence="A conflicting observation"))
        third = record(self.db, **dict(change, previous_id=second["id"], change_kind="correction",
                                       stance="Repeat", change_reason="The answers were for another lesson"))
        self.assertEqual(self.workspace.context("study", "practice")["recommendations"], [third, first])
        with self.assertRaises(sqlite3.IntegrityError), self.db.transaction() as conn:
            conn.execute("UPDATE recommendations SET stance='edited'")

    def test_objective_revision_preserves_evidence_after_id_normalization(self):
        first = record(self.db, **self.call)
        update = dict(self.call, previous_id=" " + first["id"] + " ", change_kind="objective",
                      change_reason="Less time available", stance="Short drill")
        with self.assertRaisesRegex(ValueError, "evidence"):
            record(self.db, **dict(update, evidence="No missed answers"))
        revised = record(self.db, **update)
        self.assertEqual(revised, record(self.db, **update))

    def test_concurrent_retry_and_restart(self):
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda _: record(self.db, **self.call), range(2))
        self.assertEqual(a, b)
        self.assertEqual(record(Workspace(self.root).db, **self.call), a)

        def revise(stance):
            try:
                return record(self.db, **dict(self.call, previous_id=a["id"], stance=stance,
                                              change_kind="objective", change_reason="Less time available"))
            except ValueError:
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(revise, ["Short drill", "Skip today"]))
        self.assertEqual(results.count(None), 1)
        self.assertIn(self.workspace.context("study", "practice")["recommendations"][0], results)

    def test_topic_rollup_keyword_search_and_custom_labels(self):
        from lutz_core.recommendations import History, prepare
        with patch("lutz_core.recommendations.utcnow_iso", return_value="2000-01-01T00:00:00+00:00"):
            old = record(self.db, **dict(self.call, topic="python", subject="100%_loops", stance="Trace carefully"))
        recent = record(self.db, **dict(self.call, topic="python", subject="dicts", stance="Check keys"))
        record(self.db, **dict(self.call, section="jobs", topic="python", subject="role", stance="Wait"))
        # Section-level rollup includes subtopics without leaking across sections.
        rolled = History.recall(self.db, "study")
        self.assertEqual([(r["topic"], r["subject"]) for r in rolled], [("python", "dicts")])
        self.assertFalse(History.recall(self.db, "study", "sql"))
        # Keyword search finds older records, escapes LIKE wildcards, and caps at 5.
        tools = Tools(Workspace(self.root))
        found = tools.call("lutz_context", {"section": "study", "query": "100%_"})["recommendations"]
        self.assertEqual([(r["id"], r["topic"]) for r in found], [(old["id"], "python")])
        with self.assertRaises(ValueError):
            History.recall(self.db, "study", subject="dicts", query="dicts")
        for i in range(6):
            record(self.db, **dict(self.call, topic="python", subject=f"item-{i}", stance="Match needle"))
        self.assertEqual(len(History.recall(self.db, "study", "python", query="needle")), 5)
        self.assertEqual(recent["id"], History.recall(self.db, "study", "python", "dicts")[0]["id"])
        with self.assertRaisesRegex(ValueError, "Provide summary"):
            prepare(**dict(self.call, stance=" ", labels={"stance": "summary"}))
