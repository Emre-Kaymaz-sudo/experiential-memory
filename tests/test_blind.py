import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evals import blind


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "blind" / "input.json"


class BlindTrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.write("input.json", self.data)
        self.prompt = self.run_dir / "prompt.md"
        self.prompt.write_text("Use only the relevant passages.", encoding="utf-8")

    def write(self, filename, value):
        (self.run_dir / filename).write_text(json.dumps(value), encoding="utf-8")

    def test_anonymous_packets_and_committed_deal(self):
        blind.prepare(self.run_dir, self.prompt)
        initial = (self.run_dir / "key.sha256").read_bytes()
        blind.prepare(self.run_dir, self.prompt)
        self.assertEqual(initial, (self.run_dir / "key.sha256").read_bytes())
        sheet = blind.read(self.run_dir / "packets.json")
        early = {row["id"] for row in self.data["sources"]}
        for item in sheet["packets"]:
            self.assertEqual(set(item), {"id", "question", "sources"})
            self.assertLessEqual(len(item["sources"]), sheet["source_limit"])
            self.assertTrue(all(row["id"] in early for row in item["sources"]))
        self.prompt.write_text("Use other instructions.", encoding="utf-8")
        with self.assertRaises(ValueError):
            blind.prepare(self.run_dir, self.prompt)

    def test_later_message_cannot_enter_the_same_chat_pool(self):
        late = copy.deepcopy(self.data["holdouts"][0])
        self.data["sources"].append(dict(late, id="extra", text="A late addition."))
        with self.assertRaises(ValueError):
            blind.retrieve(self.data)

    def finish_cards(self):
        blind.prepare(self.run_dir, self.prompt)
        sheet = blind.read(self.run_dir / "packets.json")
        # Two packets may legitimately lead to the same answer.
        self.write("answers.json", {p["id"]: "Sample answer." for p in sheet["packets"]})
        blind.blind(self.run_dir)

    def test_counts_equal_answers_rejections_and_control_separately(self):
        self.finish_cards()
        self.write("votes.json", {"1": ["C"], "2": []})
        self.write("control-checks.json", {"3": ["A"]})
        result = blind.score(self.run_dir)
        self.assertEqual(result["votes"]["1"], ["C"])
        self.assertEqual(result["counted_votes"]["1"], list("ABC"))
        for pair in result["pairwise"].values():
            self.assertEqual(pair["both_selected"], 1)
            self.assertEqual(pair["all_rejected"], 1)
        self.assertTrue(all(result["controls"]["3"].values()))
        self.assertEqual(blind.read(self.run_dir / "results.json"), result)

    def test_scoring_rejects_cards_changed_after_publication(self):
        self.finish_cards()
        self.write("votes.json", {"1": [], "2": []})
        with (self.run_dir / "cards.md").open("a", encoding="utf-8") as cards:
            cards.write("Changed after voting.")
        with self.assertRaises(ValueError):
            blind.score(self.run_dir)

    def test_old_run_keeps_its_cards_hash_and_original_result(self):
        # Construct the unversioned run format with fixed example packet IDs.
        questions = [{"id": "1", "text": "Which route?"},
                     {"id": "2", "text": "Was the gate open?", "control": True}]
        self.data["queries"] = questions
        self.write("input.json", self.data)
        packets = [{"id": q["id"], "question": q["text"], "sources": []} for q in questions]
        assignments = {
            q["id"]: {letter: {"arm": arm, "packet": q["id"]}
                      for letter, arm in zip("ABC", ("wiki", "criteria", "jung"))}
            for q in questions
        }
        old_input = (json.dumps(self.data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
        prompt = self.prompt.read_text(encoding="utf-8")
        key = {"input_sha256": hashlib.sha256(old_input).hexdigest(),
               "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
               "salt": "ab" * 32, "packets": packets, "assignments": assignments}
        self.write("key.private.json", key)
        key_hash = hashlib.sha256((self.run_dir / "key.private.json").read_bytes()).hexdigest()
        # Exact card bytes from the original renderer, including its final newline.
        old_cards = (
            "# Kör cevap kartları\n\n## 1. Which route?\n\n"
            "**A.** The short one.\n\n**B.** The short one.\n\n**C.** The short one.\n\n"
            "## 2. Was the gate open?\n\n"
            "**A.** Unknown.\n\n**B.** Unknown.\n\n**C.** Unknown.\n\n"
            "Kaynak kontrolü. Kişisel uyum oyu gerekmiyor.\n"
        ).encode()
        cards_hash = hashlib.sha256(old_cards).hexdigest()
        votes = {"1": ["B"]}
        self.write("answers.json", {"1": "The short one.", "2": "Unknown."})
        self.write("votes.json", votes)
        self.write("Sonuc.json", {"key_sha256": key_hash, "cards_sha256": cards_hash, "votes": votes})
        (self.run_dir / "Kor-kartlar.md").write_bytes(old_cards)
        (self.run_dir / "key.sha256").write_bytes((key_hash + "\n").encode())
        (self.run_dir / "cards.sha256").write_bytes((cards_hash + "\n").encode())
        originals = {p: p.read_bytes() for p in self.run_dir.iterdir()}
        for module, args in [("evals.blind", ["prepare", self.run_dir, "--prompt", self.prompt]),
                             ("evals.kor_uc", ["blind", self.run_dir]),
                             ("evals.blind", ["score", self.run_dir])]:
            proc = subprocess.run([sys.executable, "-m", module, *args], cwd=EXAMPLE.parents[2],
                                  capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        self.assertEqual(blind.read(self.run_dir / "Sonuc-esdeger.json")["counted_votes"], {"1": list("ABC")})
        self.assertFalse((self.run_dir / "results.json").exists())
