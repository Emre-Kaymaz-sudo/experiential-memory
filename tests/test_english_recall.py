"""Capture, recall and legacy compatibility using two invented experiences."""

import json
from pathlib import Path
import tempfile
import unittest

from src.vault_kayit import kaydet, oku_kayit
from src.vault_sorgu import sor


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def sample(name):
    return json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8"))


class EnglishRecallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)

    def test_why_and_shared_criterion_keep_both_original_quotes(self):
        greenhouse, trail = (sample(name) for name in ("greenhouse", "map"))
        first = kaydet(self.vault, greenhouse)
        second = kaydet(self.vault, trail)
        self.assertTrue(first["source_ref"].startswith("notes/Experience Memory/Sources/"))
        self.assertTrue(first["source_ref"].endswith("#^message"))
        result = sor(self.vault, "Why did I choose the pencil label?")
        self.assertEqual(result["reason_status"], "possible_explicit_evidence")
        self.assertEqual(result["reason_sources"], [first["source_id"]])
        self.assertEqual(result["sources"][0]["quote"], greenhouse["source"]["text"])
        self.assertEqual(sor(self.vault, "Why did I choose the rain?")["reason_status"], "unknown")
        comparison = sor(self.vault, "Which other experience shares the same criterion as the greenhouse label?")
        link, = comparison["related_experiences"]
        self.assertEqual((link["criterion"], link["status"]), ("legible when wet", "hypothesis"))
        quoted = {ev["ref"]: ev["quote"] for side in ("left", "right") for ev in link[side]["interpretation"]["evidence"]}
        self.assertEqual(quoted, {first["source_ref"]: greenhouse["source"]["text"],
                                  second["source_ref"]: trail["source"]["text"]})

    def test_english_registry_quotes_the_actual_note_section(self):
        root = self.vault / "notes/Experience Memory"
        root.mkdir(parents=True)
        excerpt = "The paper label stayed readable after watering."
        (self.vault / "labels.md").write_text("# Test results\n\n" + excerpt, encoding="utf-8")
        registry = [{"id": "labels", "title": "Paper label trial", "ring": "Valuation",
                     "reading": "Readability may matter.", "sources": [
                         {"path": "labels.md", "heading": "Test results", "excerpt": excerpt}]}]
        path = root / "Note-backed experiences.md"
        path.write_text("---\nproject: deneyim-bellegi\nvisibility: private\nremote_allowed: false\n---\n"
                        + "```json experience-evidence\n" + json.dumps(registry) + "\n```\n", encoding="utf-8")
        result = sor(self.vault, "Paper label trial")
        self.assertEqual(result["sources"][0]["ref"], "labels.md#Test results")
        reading, = result["interpretations"]
        self.assertEqual((reading["ring"], reading["path"]), ("Valuation", path.relative_to(self.vault).as_posix()))

    def test_existing_turkish_notes_keep_exact_content_ids_and_anchors(self):
        old_root = self.vault / "notes/Kendimi Tanıma"
        old_root.mkdir(parents=True)
        data = sample("greenhouse")
        original = kaydet(self.vault, data)
        self.assertTrue(original["source_ref"].endswith("#^mesaj"))
        source_id = original["source_id"]
        episode_id = Path(original["episode_path"]).stem
        # These are the rendered bodies from the first public on-disk format.
        source_link = f"notes/Kendimi Tanıma/Kaynaklar/{source_id}#^mesaj"
        quote = lambda value: "> ```\n> " + value + "\n> ```"
        old_bodies = {
            "source": ("# Kullanıcı mesajı\n\n**Konuşmacı** · Kullanıcı\n\n"
                       "**Sohbet kimliği** · ` sample-greenhouse `\n\n**Mesaj kimliği** · ` label-1 `\n\n"
                       "**Gönderim zamanı** · 2026-04-01T09:15:00Z\n\n" + quote(data["source"]["text"]) + "\n\n^mesaj\n"),
            "episode": (f"# {data['episode']['title']}\n\n**Deneyim kaydı** · İlişkilendirilen kullanıcı mesajları\n\n"
                        f"- [[{source_link}|Kullanıcı mesajı]] %%db-member 2026-04-01T10:00:00Z%%\n"),
            "interpretation": ("# Model yorumu · hipotez\n\n" + quote(data["interpretation"]["text"])
                               + "\n\n**İşlev** · Valuation\n\n**Ölçüt** · legible when wet\n\n"
                               + f"[[notes/Kendimi Tanıma/Deneyimler/{episode_id}|İlgili deneyim]]\n\n"
                               + f"[[{source_link}|Dayanak 1]]\n"),
        }
        snapshots = {}
        for kind, body in old_bodies.items():
            path = self.vault / original[kind + "_path"]
            head = path.read_text(encoding="utf-8").split("\n---\n", 1)[0]
            snapshots[path] = (head + "\n---\n" + body + "\nPersonal annotation.\n").encode("utf-8")
            path.write_bytes(snapshots[path])
        # Receiving an English root from another device must preserve old links on retry.
        (self.vault / "notes/Experience Memory").mkdir()
        self.assertEqual(kaydet(self.vault, data), original)
        self.assertEqual(snapshots, {path: path.read_bytes() for path in snapshots})
        self.assertEqual(oku_kayit(self.vault / original["episode_path"])["source_ids"], [source_id])
        self.assertEqual(sor(self.vault, "Why did I choose the pencil label?")["sources"][0]["ref"], original["source_ref"])
        peer = kaydet(self.vault, sample("map"))
        self.assertTrue(peer["source_ref"].endswith("#^message"))
        self.assertEqual(len(sor(self.vault, "What other experience is similar to the pencil label?")["related_experiences"]), 1)
