import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.bellek import SCHEMA, coping, load_dataset, open_store, recall, related


DAY = "2026-11-20"
NEXT = "2026-11-21"


def statement(key, episode="a", *, day=DAY, cue="gerilim", **metadata):
    return dict(id=key, episode_id=episode, said_on=day, ring="Duygulanım",
                quote="Alıntı " + key, source="Not " + key, speaker="user", cue=cue, **metadata)


def appraisal(key, src, value, dimension="coping", **metadata):
    return dict(id=key, source_statement=src, episode_id="a", dimension=dimension,
                value=value, **metadata)


def place(key, episode, src, pole="left", **metadata):
    return dict(id=key, construct_id="k", episode_id=episode, source_statement=src,
                pole=pole, **metadata)


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.db = open_store()
        self.addCleanup(self.db.close)
        load_dataset(self.db, {"episodes": [
            {"id": "a", "title": "Prova", "topic": "ses"},
            {"id": "b", "title": "Sunum", "topic": "iş"},
        ], "statements": [statement("a0"), statement("b0", "b")]})

    def construct(self, **metadata):
        return dict(id="k", left_label="belirsiz", right_label="açık",
                    source_statement="a0", **metadata)

    def test_model_appraisal_with_user_quote_stays_a_hypothesis(self):
        load_dataset(self.db, {"appraisals": [
            appraisal("a1", "a0", "available", author="model"),
            appraisal("a2", "a0", "uyum", "goal", author="model", status="confirmed"),
        ]})
        row = next(r for r in coping(self.db) if r["episode_id"] == "a")
        self.assertEqual((row["state"], row["goal"]), ("unknown", None))
        actual = self.db.execute("SELECT status FROM appraisals WHERE id='a1'").fetchone()[0]
        self.assertEqual(actual, "hypothesis")

    def test_unconfirmed_user_or_model_placements_do_not_create_neighbours(self):
        load_dataset(self.db, {"constructs": [self.construct()], "placements": [
            place("p", "a", "a0"),
            place("q", "b", "b0", author="model"),
            place("r", "b", "b0", author="user", status="hypothesis"),
        ]})
        self.assertEqual(related(self.db, "a", "k"), [])

    def test_model_construct_does_not_become_personal_through_user_placements(self):
        load_dataset(self.db, {"constructs": [self.construct(author="model")], "placements": [
            place("p", "a", "a0"), place("q", "b", "b0"),
        ]})
        self.assertEqual(related(self.db, "a", "k"), [])

    def test_model_classification_cannot_establish_a_users_tension_or_recall_cue(self):
        load_dataset(self.db, {"episodes": [{"id": "c", "title": "Ders", "topic": "ses"}],
                               "statements": [statement("c0", "c", author="model")]})
        self.assertNotIn("c", {r["episode_id"] for r in coping(self.db)})
        row = next(r for r in recall(self.db, ["gerilim"]) if r["episode_id"] == "c")
        self.assertEqual(row["hits"], 0)

    def test_unknown_metadata_rolls_back_without_falling_back_to_curator(self):
        with self.assertRaises(ValueError):
            load_dataset(self.db, {"statements": [statement("temp")],
                                   "appraisals": [appraisal("u", "temp", "available", actor="model")]})
        self.assertIsNone(self.db.execute("SELECT id FROM statements WHERE id='temp'").fetchone())

    def test_disputed_goal_and_coping_return_all_sources_until_a_later_resolution(self):
        load_dataset(self.db, {"statements": [statement("a1"), statement("a2", day=NEXT)],
                               "appraisals": [
                                   appraisal("z", "a0", "available"), appraisal("a", "a1", "unavailable"),
                                   appraisal("x", "a0", "tempo", "goal"), appraisal("y", "a1", "denge", "goal"),
                                   appraisal("n", "a2", "unavailable")]})
        rows = {r["episode_id"]: r for r in coping(self.db, DAY)}
        self.assertEqual((rows["a"]["state"], rows["a"]["goal"]), ("unknown", None))
        for dim in ("goal", "coping"):
            self.assertEqual({c["source"] for c in rows["a"]["conflicts"][dim]}, {"Not a0", "Not a1"})
        current = next(r for r in coping(self.db, NEXT) if r["episode_id"] == "a")
        self.assertEqual(current["state"], "unavailable")
        self.assertNotIn("coping", current["conflicts"])

    def test_disputed_placement_excludes_anchor_and_peer_until_later_resolution(self):
        load_dataset(self.db, {"constructs": [self.construct()], "statements": [
            statement("b1", "b"), statement("b2", "b", day=NEXT)
        ], "placements": [place("anchor", "a", "a0"), place("z", "b", "b0"),
                           place("a", "b", "b1", "right"), place("later", "b", "b2")]})
        self.assertEqual(related(self.db, "a", "k", DAY), [])
        self.assertEqual(related(self.db, "b", "k", DAY), [])
        self.assertEqual([r["episode_id"] for r in related(self.db, "a", "k", NEXT)], ["b"])

    def test_existing_curated_store_migrates_and_reopens(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.sqlite"
            old = sqlite3.connect(path)
            try:
                old.executescript(SCHEMA)
                old.execute("INSERT INTO episodes VALUES ('a','Prova','ses')")
                old.execute("INSERT INTO statements VALUES (?,?,?,?,?,?,?,?)", (
                    "a0", "a", "Gerildim.", "Defter", "user", DAY, "Duygulanım", "gerilim"))
                old.commit()
            finally:
                old.close()
            for _ in range(2):
                migrated = open_store(path)
                try:
                    self.assertEqual(coping(migrated)[0]["affect_source"], "Defter")
                    meta = migrated.execute("SELECT author,status FROM statements").fetchone()
                    self.assertEqual(tuple(meta), ("curator", "confirmed"))
                finally:
                    migrated.close()
