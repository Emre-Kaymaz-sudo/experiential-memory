import copy
import json
from pathlib import Path
import tempfile
import unittest

from evals import kor_uc


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "blind" / "input.json"


class BlindTrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.write("input.json", self.data)
        self.prompt = self.run_dir / "prompt.md"
        self.prompt.write_text("Yalnız ilgili pasajlarla cevapla.", encoding="utf-8")

    def write(self, filename, value):
        (self.run_dir / filename).write_text(json.dumps(value), encoding="utf-8")

    def test_anonymous_packets_and_committed_deal(self):
        kor_uc.prepare(self.run_dir, self.prompt)
        initial = (self.run_dir / "key.sha256").read_bytes()
        kor_uc.prepare(self.run_dir, self.prompt)
        self.assertEqual(initial, (self.run_dir / "key.sha256").read_bytes())
        sheet = kor_uc.read(self.run_dir / "packets.json")
        early = {row["id"] for row in self.data["sources"]}
        for item in sheet["packets"]:
            self.assertEqual(set(item), {"id", "question", "sources"})
            self.assertLessEqual(len(item["sources"]), sheet["source_limit"])
            self.assertTrue(all(row["id"] in early for row in item["sources"]))
        self.prompt.write_text("Farklı bir talimat", encoding="utf-8")
        with self.assertRaises(ValueError):
            kor_uc.prepare(self.run_dir, self.prompt)

    def test_later_message_cannot_enter_the_same_chat_pool(self):
        late = copy.deepcopy(self.data["holdouts"][0])
        self.data["sources"].append(dict(late, id="extra", text="Sonradan eklenen cümle."))
        with self.assertRaises(ValueError):
            kor_uc.retrieve(self.data)

    def finish_cards(self):
        kor_uc.prepare(self.run_dir, self.prompt)
        sheet = kor_uc.read(self.run_dir / "packets.json")
        # Two packets may legitimately lead to the same answer.
        self.write("answers.json", {p["id"]: "Temsili cevap." for p in sheet["packets"]})
        kor_uc.blind(self.run_dir)

    def test_counts_equal_answers_rejections_and_control_separately(self):
        self.finish_cards()
        self.write("votes.json", {"1": ["C"], "2": []})
        self.write("control-checks.json", {"3": ["A"]})
        result = kor_uc.score(self.run_dir)
        self.assertEqual(result["votes"]["1"], ["C"])
        self.assertEqual(result["counted_votes"]["1"], list("ABC"))
        for pair in result["pairwise"].values():
            self.assertEqual(pair["both_selected"], 1)
            self.assertEqual(pair["all_rejected"], 1)
        self.assertTrue(all(result["controls"]["3"].values()))

    def test_scoring_rejects_cards_changed_after_publication(self):
        self.finish_cards()
        self.write("votes.json", {"1": [], "2": []})
        with (self.run_dir / "Kor-kartlar.md").open("a", encoding="utf-8") as cards:
            cards.write("Değişiklik")
        with self.assertRaises(ValueError):
            kor_uc.score(self.run_dir)
