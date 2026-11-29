"""End-to-end checks on invented conversations and temporary vaults."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "deneyim.py"


def fixture():
    return {
        "recorded_at": "2025-04-04T10:01:00Z",
        "source": {
            "thread_id": "synthetic-workshop", "message_id": "message-1",
            "speaker": "user", "sent_at": "2025-04-04T10:00:00Z",
            "text": "Etiketi büyüttüm çünkü atölyede uzaktan okunmasını istedim.",
        },
        "episode": {"id": "label-size", "title": "Atölye etiketi"},
        "interpretation": {
            "id": "readability", "text": "Okunabilirlik seçimi etkilemiş olabilir.",
            "criterion": "Uzaktan okunabilirlik", "ring": "Değer biçme",
        },
    }


class PublicCore(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.vault = Path(directory.name)

    def cli(self, *args, data=None, ok=True, vault=None):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
        result = subprocess.run(
            [sys.executable, str(CLI), "--vault", str(vault or self.vault), *args],
            input=payload, capture_output=True, cwd=self.vault,
        )
        self.assertEqual(result.returncode == 0, ok, (result.stdout, result.stderr))
        return json.loads(result.stdout.decode("utf-8"))

    def test_capture_query_and_retry_without_vault_code(self):
        (self.vault / "beyin.py").write_text("raise AssertionError()", encoding="utf-8")
        data = fixture()
        first = self.cli("kaydet", data=data)
        self.assertEqual(first, self.cli("kaydet", "--file", "-", data=data))
        episode = (self.vault / first["episode_path"]).read_text("utf-8")
        self.assertEqual(episode.count("%%db-member"), 1)
        result = self.cli("sor", "Etiketi neden büyüttüm?")
        self.assertEqual(result["sources"][0]["quote"], data["source"]["text"])
        self.assertEqual(result["sources"][0]["source_kind"], "user_message")
        self.assertEqual(result["sources"][0]["ref"], first["source_ref"])
        self.assertEqual(result["reason_sources"], [first["source_id"]])
        self.assertEqual(result["interpretations"][0]["status"], "hypothesis")
        self.assertEqual(result["master_prompt"], (REPO / "prompts/master-prompt.md").read_text("utf-8"))

    def test_historical_cutoff_and_project_isolation(self):
        data = fixture()
        data["project"] = "fixture-study"
        self.cli("kaydet", data=data)
        self.assertFalse(self.cli("sor", "Atölye etiketi")["sources"])
        query = ["sor", "Atölye etiketi", "--project", "fixture-study"]
        self.assertFalse(self.cli(*query, "--as-of", "2025-04-04T10:00:30Z")["sources"])
        self.assertTrue(self.cli(*query, "--as-of", "2025-04-04")["sources"])

    def test_graph_passage_matches_the_current_note(self):
        root = self.vault / "notes/Kendimi Tanıma"
        root.mkdir(parents=True)
        note = self.vault / "plan.md"
        excerpt = "Panoya büyük bir levha takıldı."
        note.write_text("# Pano\n\n" + excerpt, encoding="utf-8")
        registry = [{
            "id": "fixture-board", "title": "Atölye panosu", "ring": "Duyum",
            "reading": "Levha görülebilir bir değişiklik.", "sources": [
                {"path": "plan.md", "heading": "Pano", "excerpt": excerpt},
            ],
        }]
        (root / "Not kaynaklı deneyimler.md").write_text(
            "---\nproject: deneyim-bellegi\nvisibility: private\nremote_allowed: false\n---\n"
            + "```json deneyim-belge-dizini\n" + json.dumps(registry) + "\n```\n",
            encoding="utf-8",
        )
        query = ["sor", "Atölye panosu"]
        result = self.cli(*query)
        self.assertEqual(len(result["sources"]), 1)
        passage = result["sources"][0]
        self.assertEqual(passage["source_kind"], "note_passage")
        self.assertEqual((passage["ref"], passage["line"]), ("plan.md#Pano", 3))
        self.assertEqual(passage["quote"], excerpt)
        self.assertIsNone(passage["speaker"])
        self.assertFalse(self.cli(*query, "--as-of", "2025-04-04")["sources"])
        note.write_text("# Pano\n\nLevha değiştirildi.", encoding="utf-8")
        self.assertFalse(self.cli(*query)["sources"])

    def test_invalid_vault_and_non_user_payload(self):
        result = self.cli("sor", "Pano", ok=False, vault=self.vault / "missing")
        self.assertEqual(result["status"], "error")
        data = fixture()
        data["source"]["speaker"] = "assistant"
        result = self.cli("kaydet", data=data, ok=False)
        self.assertEqual(result["status"], "error")
        self.assertFalse((self.vault / "notes").exists())


if __name__ == "__main__":
    unittest.main()
