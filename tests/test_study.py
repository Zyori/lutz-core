import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

from lutz_core import study
from lutz_core.db import Database


class StudyTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Database(Path(folder) / "practice.sqlite")

    def test_custom_cards_restart_and_due_dates(self):
        self.assertIsNone(study.summary(self.db)["lesson"])
        card = ("French", "Bread", "Pain", "A bakery sells it.", "Le pain.")
        for _ in range(2):
            self.assertEqual(study.add_card(self.db, *card)["card_id"], 1)
        with self.assertRaises(ValueError):
            study.add_card(self.db, "French", "Bread", "Baguette")
        with patch.object(study, "utcnow_iso", return_value="2026-01-01T23:59:00+00:00"):
            lesson = study.summary(self.db)["lesson"]
            self.assertEqual(
                lesson, {"number": 1, "card_id": 1, "topic": card[0], "prompt": card[1], "hint": card[3]}
            )
            check = study.answer(self.db, 1, 1, "Pomme")
            self.assertEqual(
                check,
                {"correct": False, "expected": "Pain", "feedback": "Le pain.", "next_review": "2026-01-02"},
            )
            self.assertEqual(study.summary(self.db)["due"], 0)
        db = Database(self.db.path)
        with patch.object(study, "utcnow_iso", return_value="2026-01-02T00:00:00+00:00"):
            study.add_card(db, "French", "Water", "Eau")
            self.assertEqual(study.summary(db)["lesson"]["card_id"], 1)
            corrected = study.answer(db, 2, 1, "pain")
            self.assertTrue(corrected["correct"])
            self.assertEqual(corrected["next_review"], "2026-01-16")
            self.assertEqual(study.answer(db, 1, 1, "Pomme"), check)
            info = study.summary(db)
            self.assertEqual((info["streak"], info["completed"], info["due"]), (2, 2, 1))

    def test_validation_and_replay(self):
        study.sample_deck(self.db)
        study.sample_deck(self.db)
        self.assertEqual(study.summary(self.db)["total"], 3)
        for bad in ((True, 1, "1"), (1, 2, "2"), (1, 1, ""), (2, 1, "3"), (1, 1, ["1"])):
            with self.assertRaises(ValueError):
                study.answer(self.db, *bad)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: study.answer(self.db, 1, 1, "1"), range(4)))
        self.assertTrue(all(r == results[0] and r["correct"] for r in results))
        self.assertEqual(study.summary(self.db)["completed"], 1)
        with self.assertRaises(ValueError):
            study.answer(self.db, 1, 1, "2")

    def test_course_adapters_preserve_first_attempt_and_reflection(self):
        def submit(**body):
            study.submit_session(
                self.db,
                body,
                total=2,
                clock=lambda: "2026-02-02T00:00:00+00:00",
                day=lambda stamp: date.fromisoformat(stamp[:10]),
                checks_for=lambda history, number: [{"direction": "west"}],
                expected_for=lambda check: check["direction"],
            )

        attempt = {"action": "attempt", "lesson": 1, "answers": ["east"], "work": "Follow the sunset."}
        finish = {"action": "complete", "lesson": 1, "rating": "repeat", "takeaway": "Sunset is west."}
        with self.assertRaises(ValueError):
            submit(**finish)
        submit(**attempt)
        with self.assertRaises(ValueError):
            submit(**dict(attempt, answers=["west"]))
        with closing(self.db.connect()) as conn:
            history, pending = study.load_sessions(conn)
            self.assertFalse(history)
            self.assertIsNone(pending["completed_at"])
        submit(**finish)
        submit(**finish)
        with closing(self.db.connect()) as conn:
            history, pending = study.load_sessions(conn)
            self.assertIsNone(pending)
            (record,) = history
            self.assertEqual(record["work"], attempt["work"])
            self.assertEqual(record["takeaway"], finish["takeaway"])
