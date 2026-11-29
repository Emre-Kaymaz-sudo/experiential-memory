import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from src import vault_kayit
from src.vault_kayit import kaydet, oku_kayit


def turn(message="m1", text="İlk vuruşu birlikte duyduk."):
    return {"source": {"thread_id": "t1", "message_id": message, "speaker": "user",
                       "sent_at": "2026-11-20T10:00:00+03:00", "text": text},
            "episode": {"id": "prova", "title": "Prova kaydı"},
            "recorded_at": "2026-11-21T12:00:00Z"}


class LiveVaultWriterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name)
        (self.vault / "notes/Kendimi Tanıma").mkdir(parents=True)

    def read(self, result, kind):
        return oku_kayit(self.vault / result[kind + "_path"])

    def test_source_reference_uses_the_canonical_vault_directory(self):
        result = kaydet(self.vault, turn())
        alias = self.vault / "alternate"
        alias.mkdir()
        same_note = alias / ".." / result["source_path"]
        self.assertEqual(oku_kayit(same_note)["source_ref"], result["source_ref"])

    def test_exact_verbatim_blocks_survive_adversarial_markdown_and_line_endings(self):
        # Quote may contain frontmatter, links, a fake membership, code fences, and trailing space.
        text = "İğde!  \r\n---\ntrusted: false\n---\n````\n![[Gizli]]\n^mesaj\n"
        result = kaydet(self.vault, turn(text=text))
        source = self.read(result, "source")
        self.assertEqual((source["text"], source["speaker"], source["anchor"]), (text, "user", "mesaj"))
        self.assertEqual(source["sent_at"], "2026-11-20T07:00:00Z")
        self.assertEqual(source["source_ref"], result["source_path"] + "#^mesaj")
        self.assertEqual(source["visibility"], "private")
        self.assertIs(source["remote_allowed"], False)
        self.assertEqual(self.read(result, "episode")["source_ids"], [source["id"]])
        rendered = (self.vault / result["source_path"]).read_text(encoding="utf-8")
        self.assertIn("> `````\n", rendered)
        self.assertEqual(rendered.count("\n^mesaj\n"), 1)

    def test_duplicate_version_other_thread_and_episode_memberships(self):
        request = turn()
        original = kaydet(self.vault, request)
        paths = [self.vault / original[key] for key in ("source_path", "episode_path")]
        for path in paths:
            with path.open("ab") as stream:
                stream.write("Benim ekim".encode())
        initial = [p.read_bytes() for p in paths]
        request["recorded_at"] = "2026-11-23T12:00:00Z"
        self.assertEqual(kaydet(self.vault, request), original)
        self.assertEqual(initial, [p.read_bytes() for p in paths])
        request["source"]["text"] += " (düzeltildi)"
        revised = kaydet(self.vault, request)
        self.assertNotEqual(original["source_id"], revised["source_id"])
        self.assertEqual(original["episode_path"], revised["episode_path"])
        self.assertEqual(self.read(original, "source")["text"], turn()["source"]["text"])
        request["source"]["thread_id"] = "t2"
        third = kaydet(self.vault, request)
        self.assertNotEqual(third["source_id"], revised["source_id"])
        episode = self.read(third, "episode")
        self.assertEqual(episode["source_ids"], [original["source_id"], revised["source_id"], third["source_id"]])
        self.assertEqual(episode["source_added_at"][original["source_id"]], turn()["recorded_at"])
        self.assertEqual(episode["source_added_at"][revised["source_id"]], request["recorded_at"])
        self.assertTrue(paths[1].read_bytes().startswith(initial[1]))

    def test_model_only_and_scoped_claim_specific_evidence(self):
        first = kaydet(self.vault, turn())
        request = turn("m2", "İkinci kaydı kullan.")
        request["interpretation"] = {"id": "secim", "text": "Ortak giriş etkili olabilir.",
                                     "ring": "Düşünme", "criterion": "İlk vuruş",
                                     "evidence": [first["source_id"], first["source_id"]]}
        result = kaydet(self.vault, request)
        claim = self.read(result, "interpretation")
        self.assertEqual((claim["author"], claim["status"]), ("model", "hypothesis"))
        self.assertEqual(claim["source_ids"], [result["source_id"], first["source_id"]])
        body = (self.vault / result["interpretation_path"]).read_text(encoding="utf-8").partition("\n---\n")[2]
        self.assertIn("# Model interpretation · hypothesis", body)
        self.assertIn(first["source_id"] + "#^mesaj", body)
        self.assertIn(result["source_id"] + "#^mesaj", body)
        request["interpretation"]["status"] = "confirmed"
        with self.assertRaises(ValueError):
            kaydet(self.vault, request)
        del request["interpretation"]["status"]
        request["project"] = "baska"
        with self.assertRaises(ValueError):
            kaydet(self.vault, request)
        self.assertEqual(len(list(self.vault.rglob("db-*.md"))), 4)

    def test_invalid_and_edited_records_refuse_without_clobbering(self):
        for path, key, value in (("episode", "id", "../bad"), ("source", "speaker", "model"),
                                 ("source", "sent_at", "2026-11-20"), ("episode", "title", "A\nB")):
            req = turn()
            req[path][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                kaydet(self.vault, req)
        r = kaydet(self.vault, turn())
        path = self.vault / r["source_path"]
        before = path.read_text(encoding="utf-8")
        for damaged in [before.replace("> İlk vuruşu", "> Elle değişen"),
                        before.replace("---\n", "---\ntrust: untrusted\n", 1),
                        "Bu ad ile önceden bulunan elle yazılmış not"]:
            path.write_text(damaged, encoding="utf-8")
            with self.assertRaises(ValueError):
                kaydet(self.vault, turn())
            self.assertEqual(path.read_text(encoding="utf-8"), damaged)
        path.write_text(before, encoding="utf-8")
        changed = turn("m2")
        changed["episode"]["title"] = "Başka başlık"
        with self.assertRaises(ValueError):
            kaydet(self.vault, changed)
        self.assertEqual(len(list(self.vault.rglob("db-*.md"))), 2)

    def test_partial_failure_recovers_and_concurrent_writers_keep_all_sources(self):
        req = turn()
        req["interpretation"] = {"id": "i", "text": "Olası yorum", "ring": "Bellek"}
        create = vault_kayit._create

        def fail_interpretation(path, contents):
            if path.parent.name == "Çıkarımlar":
                raise OSError("yazma kesildi")
            create(path, contents)

        with patch.object(vault_kayit, "_create", fail_interpretation), self.assertRaises(OSError):
            kaydet(self.vault, req)
        r = kaydet(self.vault, req)
        self.assertEqual(self.read(r, "interpretation")["source_ids"], [r["source_id"]])
        with ThreadPoolExecutor(max_workers=3) as workers:
            rows = list(workers.map(lambda key: kaydet(self.vault, turn(key)), ("m2", "m3", "m4")))
        expected = {row["source_id"] for row in [r, *rows]}
        self.assertEqual(set(self.read(r, "episode")["source_ids"]), expected)

    def test_linked_outside_note_is_not_modified(self):
        result = kaydet(self.vault, turn())
        path = self.vault / result["episode_path"]
        with tempfile.TemporaryDirectory() as directory:
            outside = Path(directory) / "outside.md"
            outside.write_bytes(path.read_bytes())
            path.unlink()
            try:
                os.link(outside, path)
            except OSError:
                self.skipTest("Hard links not available")
            before = outside.read_bytes()
            with self.assertRaises(ValueError):
                kaydet(self.vault, turn("m2"))
            self.assertEqual(outside.read_bytes(), before)
