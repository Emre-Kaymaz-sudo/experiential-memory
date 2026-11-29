"""Project SQLite receipts into the vault's daily and aggregate Markdown indexes."""

from collections import defaultdict
from codecs import BOM_UTF8
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from src.receipt_sources import receipt_source
from src.vault_kayit import _create, _safe


AGGREGATE = "knowledge/v3/outcomes.md"
FRONTMATTER = '---\n{\n  "generated": true,\n  "kind": "receipt-index"\n}\n---\n'
DAILY_HEADER = FRONTMATTER + "# Recorded outcomes\n\nAgent-authored claims, not independently verified facts.\n\n"
TOTAL_HEADER = FRONTMATTER + "# Outcome source index\n\nThis index links semantic receipts. It is not an automatic knowledge compiler.\n\n"


def _source_backed_subset(raw, header, entries, separator, pending):
    """Accept only complete canonical blocks, in order, with a verified incoming row."""
    prefix = header.encode("utf-8")
    if not raw.startswith(prefix):
        return False
    offset = len(prefix)
    includes_import = False
    for source, text in entries:
        block = ((separator if offset > len(prefix) else "") + text).encode("utf-8")
        if raw.startswith(block, offset):
            offset += len(block)
            if source in pending:
                includes_import = True
    return includes_import and offset == len(raw)


def _write_view(vault, relative, original, content):
    path = _safe(vault, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    if original is None:
        # Exclusive creation also protects a file that arrived since the scan.
        _create(path, content)
        return
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".receipt-", suffix=".tmp")
    staged = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        if _safe(vault, relative).read_bytes() != original:
            raise ValueError("receipt view changed during projection")
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _markdown_layout(raw):
    """Normalize only whole-file encoding conventions, preserving mixed line endings as edits."""
    bom = raw.startswith(BOM_UTF8)
    body = raw[len(BOM_UTF8):] if bom else raw
    crlf = b"\r\n" in body and b"\n" not in body.replace(b"\r\n", b"")
    return (body.replace(b"\r\n", b"\n") if crlf else body), bom, crlf


def project(vault: Path, db: sqlite3.Connection, imported: set[str], historical: set[str]) -> list[dict]:
    """Merge verified receipts inside the caller's transaction. Report conflicts per view."""
    db.execute("CREATE TABLE IF NOT EXISTS receipt_views(path TEXT PRIMARY KEY, hash TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS receipt_view_imports("
               "path TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(path,source))")
    by_day = defaultdict(list)
    for (payload,) in db.execute("SELECT payload FROM receipts ORDER BY id"):
        event = json.loads(payload)
        if not event.get("created_at"):
            continue
        source = receipt_source(event)
        if source not in historical:
            at = event["created_at"]
            by_day[at[:10]].append((at, source, event["summary"]))

    views = {}
    outcomes = []
    new_evidence = []
    for day, items in sorted(by_day.items()):
        daily = f"daily/v3/{day}.md"
        entries = []
        for at, source, summary in sorted(items):
            entries.append((source, f"## {at}\n\n{summary}\n\nSource: [[{source}]]\n"))
            outcomes.append((source, f"- {day}: {summary}\n  Source: [[{source}]]\n"))
            if source in imported:
                new_evidence.extend(((daily, source), (AGGREGATE, source)))
        views[daily] = (DAILY_HEADER, entries, "\n")
    if outcomes:
        views[AGGREGATE] = (TOTAL_HEADER, outcomes, "")

    # If a view has a handwritten edit, keep evidence for that view alone. A
    # clean incoming copy can arrive on a later sync, after SQLite already has the event.
    db.executemany("INSERT OR IGNORE INTO receipt_view_imports(path,source) VALUES (?,?)", new_evidence)
    pending = defaultdict(set)
    for relative, source in db.execute("SELECT path,source FROM receipt_view_imports"):
        pending[relative].add(source)
    tracked = dict(db.execute("SELECT path,hash FROM receipt_views"))
    conflicts = []
    for name, (header, entries, separator) in views.items():
        content = header + separator.join(text for _, text in entries)
        desired = hashlib.sha256(content.encode("utf-8")).hexdigest()
        relative = Path(name)
        try:
            path = _safe(vault, relative)
            raw = path.read_bytes() if path.exists() else None
            if raw is None and name in tracked:
                raise ValueError("receipt view was deleted; deletion preserved")
            normalized, bom, crlf = _markdown_layout(raw or b"")
            old = hashlib.sha256(normalized).hexdigest() if raw is not None else None
            if raw is not None and old != desired and old != tracked.get(name):
                if (tracked.get(name) == desired
                        or not _source_backed_subset(normalized, header, entries, separator, pending[name])):
                    raise ValueError("manual receipt view edit preserved")
            if old != desired:
                formatted = content.replace("\n", "\r\n") if crlf else content
                _write_view(vault, relative, raw, ("\ufeff" if bom else "") + formatted)
        except (OSError, RuntimeError, ValueError) as exc:
            conflicts.append({"source": name, "reason": str(exc)})
            continue
        db.execute("INSERT OR REPLACE INTO receipt_views(path,hash) VALUES (?,?)", (name, desired))
        if pending[name]:
            db.execute("DELETE FROM receipt_view_imports WHERE path=?", (name,))
    return conflicts
