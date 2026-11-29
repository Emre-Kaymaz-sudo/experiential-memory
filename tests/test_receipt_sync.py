"""Public CLI integration tests using two disposable vaults and synthetic receipts."""

import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from codecs import BOM_UTF8
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path


CLI = Path(__file__).resolve().parents[1] / "deneyim.py"
DAY = "2025-02-03"
DAILY = f"daily/v3/{DAY}.md"
TOTAL = "knowledge/v3/outcomes.md"


class ReceiptSyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.local = Path(tmp.name) / "local"
        self.remote = Path(tmp.name) / "remote"
        for vault in (self.local, self.remote):
            (vault / "receipts").mkdir(parents=True)
            (vault / "evidence.md").write_text("Synthetic field notes.\n", encoding="utf-8")

    @staticmethod
    def state(vault):
        return vault.with_name(vault.name + "-state")

    def sync(self, vault, *, conflict=False):
        command = [sys.executable, "-B", str(CLI), "--vault", str(vault),
                   "sync", "--state", str(self.state(vault))]
        proc = subprocess.run(command, cwd=vault, capture_output=True, timeout=30)
        self.assertTrue(proc.stdout, proc.stderr.decode(errors="replace"))
        result = json.loads(proc.stdout)
        self.assertEqual(result["status"], "conflict" if conflict else "succeeded", result)
        self.assertEqual(proc.returncode == 0, not conflict, result)
        self.assertEqual(bool(result["conflicts"]), conflict, result)
        return result

    @staticmethod
    def add(vault, event_id, title, hour, *, detail="", ref="evidence.md", windows=False):
        # Independent fixture writer for the native Markdown wire format.
        metadata = {
            "kind": "receipt", "event_id": event_id, "harness": "codex", "refs": [ref],
            "visibility": "internal", "created_at": f"{DAY}T{hour:02d}:00:00+00:00",
            "session": "field-trip",
        }
        summary = title + "." + ("\n\n" + detail if detail else "")
        text = "---\n" + json.dumps(metadata, ensure_ascii=False, indent=2) + "\n---\n" + summary + "\n"
        digest = hashlib.sha256(event_id.encode()).hexdigest()[:8]
        name = f"receipts/{DAY} - {title} ({digest}).md"
        raw = text.replace("\n", "\r\n").encode("utf-8-sig") if windows else text.encode("utf-8")
        (vault / name).write_bytes(raw)
        return name

    def deliver(self, *paths):
        for name in paths:
            dst = self.local / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.remote / name, dst)

    def events(self, vault):
        database = self.state(vault) / "receipt-sync.sqlite3"
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            return {key: json.loads(payload) for key, payload in db.execute("SELECT id,payload FROM receipts")}

    def assert_view(self, name, *sources):
        text = (self.local / name).read_text(encoding="utf-8")
        links = [line.strip() for line in text.splitlines() if line.strip().startswith("Source: [[")]
        self.assertEqual(links, [f"Source: [[{ref}]]" for ref in sources])

    def test_two_writers_merge(self):
        common = self.add(self.local, "start", "Baseline recorded", 8)
        self.add(self.remote, "start", "Baseline recorded", 8)
        self.sync(self.local)
        self.sync(self.remote)
        published = self.add(self.local, "release", "Sample release published", 10)
        detail = "The field notebook records a second measurement."
        field = self.add(self.remote, "field", "Field trial completed", 9, detail=detail)
        self.sync(self.local)
        self.sync(self.remote)
        local_events = self.events(self.local)
        # File sync delivers the other device's source and generated indexes.
        self.deliver(field, DAILY, TOTAL)
        # The second device uses a UTF-8 BOM and Windows line endings.
        index_path = self.local / TOTAL
        index_path.write_bytes(BOM_UTF8 + index_path.read_bytes().replace(b"\n", b"\r\n"))
        originals = {r: (self.local / r).read_bytes() for r in (common, field, published)}
        self.assertEqual(self.sync(self.local)["receipts_imported"], 1)
        expected_foreign = {
            "event_id": "field", "created_at": f"{DAY}T09:00:00+00:00", "session": "field-trip",
            "harness": "codex", "refs": ["evidence.md"], "summary": "Field trial completed.\n\n" + detail,
        }
        self.assertEqual(self.events(self.local), {**local_events, "field": expected_foreign})
        for name in (DAILY, TOTAL):
            self.assert_view(name, common, field, published)
        indexes = {r: (self.local / r).read_bytes() for r in (DAILY, TOTAL)}
        self.assertTrue(indexes[TOTAL].startswith(BOM_UTF8))
        self.assertNotIn(b"\n", indexes[TOTAL].replace(b"\r\n", b""))
        self.assertEqual(self.sync(self.local)["receipts_imported"], 0)
        for path, raw in {**originals, **indexes}.items():
            self.assertEqual((self.local / path).read_bytes(), raw)

    def test_manual_annotation_survives_then_canonical_remote_view_can_merge(self):
        left = self.add(self.local, "local", "Local record", 8)
        right = self.add(self.remote, "remote", "Field record", 9)
        self.sync(self.local)
        self.sync(self.remote)
        self.deliver(right, TOTAL)
        path = self.local / TOTAL
        edited = path.read_bytes() + "Handwritten observation.\n".encode()
        path.write_bytes(edited)
        for imported in (1, 0):
            result = self.sync(self.local, conflict=True)
            self.assertEqual(result["receipts_imported"], imported)
            self.assertIn(TOTAL, [r["source"] for r in result["conflicts"]])
            self.assertEqual(path.read_bytes(), edited)
        self.deliver(TOTAL)
        self.assertEqual(self.sync(self.local)["receipts_imported"], 0)
        self.assert_view(TOTAL, left, right)

    def test_deleted_row_is_preserved_even_when_an_unrelated_receipt_arrives(self):
        self.add(self.local, "first", "First measurement", 8)
        self.sync(self.local)
        path = self.local / TOTAL
        earlier = path.read_bytes()
        self.add(self.local, "second", "Second measurement", 9)
        self.sync(self.local)
        path.write_bytes(earlier)
        self.sync(self.local, conflict=True)
        self.assertEqual(path.read_bytes(), earlier)
        self.assertEqual(set(self.events(self.local)), {"first", "second"})
        self.deliver(self.add(self.remote, "third", "Remote measurement", 10))
        for imported in (1, 0):
            result = self.sync(self.local, conflict=True)
            self.assertEqual(result["receipts_imported"], imported)
            self.assertIn(TOTAL, [item["source"] for item in result["conflicts"]])
            self.assertEqual(path.read_bytes(), earlier)
        self.assertEqual(set(self.events(self.local)), {"first", "second", "third"})

    def test_known_event_collision_keeps_both_files_and_allows_unrelated_import(self):
        old = self.add(self.local, "same", "Local account", 8)
        self.sync(self.local)
        before = self.events(self.local)["same"]
        clash = self.add(self.remote, "same", "Different account", 9)
        valid = self.add(self.remote, "other", "Independent report", 10)
        self.deliver(clash, valid)
        originals = {r: (self.local / r).read_bytes() for r in (old, clash, valid)}
        self.assertEqual(self.sync(self.local, conflict=True)["receipts_imported"], 1)
        self.assertEqual(self.events(self.local)["same"], before)
        for name in (DAILY, TOTAL):
            self.assert_view(name, old, valid)
        for ref, raw in originals.items():
            self.assertEqual((self.local / ref).read_bytes(), raw)

    def test_deleted_index_stays_deleted(self):
        source = self.add(self.local, "first", "First measurement", 8)
        self.sync(self.local)
        (self.local / TOTAL).unlink()
        result = self.sync(self.local, conflict=True)
        self.assertIn(TOTAL, [item["source"] for item in result["conflicts"]])
        self.assertFalse((self.local / TOTAL).exists())
        self.assert_view(DAILY, source)

    def test_two_sync_processes_import_each_receipt_once(self):
        first = self.add(self.local, "one", "First observation", 8)
        second = self.add(self.local, "two", "Second observation", 9)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.sync, (self.local, self.local)))
        self.assertEqual(sorted(r["receipts_imported"] for r in results), [0, 2])
        self.assertEqual(set(self.events(self.local)), {"one", "two"})
        for view in (DAILY, TOTAL):
            self.assert_view(view, first, second)

    def test_two_new_copies_claiming_one_id_are_both_preserved(self):
        a = self.add(self.local, "collision", "First record", 8)
        b = self.add(self.local, "collision", "Other record", 9)
        before = [(self.local / p).read_bytes() for p in (a, b)]
        for _ in range(2):
            self.assertEqual(self.sync(self.local, conflict=True)["receipts_imported"], 0)
            self.assertEqual(self.events(self.local), {})
        self.assertEqual([(self.local / p).read_bytes() for p in (a, b)], before)

    def test_reference_arriving_later_enables_import_without_editing_windows_markdown(self):
        ref = "café-measurement.md"
        name = self.add(self.local, "measurement", "Time recorded", 8, ref=ref, windows=True)
        original = (self.local / name).read_bytes()
        self.assertEqual(self.sync(self.local, conflict=True)["receipts_imported"], 0)
        self.assertEqual(self.events(self.local), {})
        (self.local / ref).write_text("Synthetic measurement.\n", encoding="utf-8")
        self.assertEqual(self.sync(self.local)["receipts_imported"], 1)
        self.assertEqual(self.events(self.local)["measurement"]["refs"], [ref])
        self.assertEqual((self.local / name).read_bytes(), original)
        for view in (DAILY, TOTAL):
            self.assert_view(view, name)

    def test_historical_receipt_is_preserved_outside_current_indexes(self):
        archived = self.add(self.local, "archive", "Archived measurement", 8)
        current = self.add(self.local, "current", "Current measurement", 9)
        original = (self.local / archived).read_bytes()
        state = self.state(self.local)
        state.mkdir()
        (state / "v2-migration.json").write_text(
            json.dumps({"historical_receipts": [archived]}), encoding="utf-8"
        )
        self.assertEqual(self.sync(self.local)["receipts_imported"], 1)
        self.assertEqual(set(self.events(self.local)), {"current"})
        self.assertEqual((self.local / archived).read_bytes(), original)
        for view in (DAILY, TOTAL):
            self.assert_view(view, current)


if __name__ == "__main__":
    unittest.main()
