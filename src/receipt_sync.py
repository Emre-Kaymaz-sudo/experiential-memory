"""Reconcile a vault's Markdown receipts with one device's SQLite index."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from src.receipt_sources import discover
from src.receipt_views import project


def historical_sources(state: Path) -> set[str]:
    marker = state / "v2-migration.json"
    if not marker.exists():
        return set()
    migration = json.loads(marker.read_text(encoding="utf-8-sig"))
    paths = migration.get("historical_receipts") if isinstance(migration, dict) else None
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise ValueError("Invalid historical_receipts list in v2-migration.json")
    return set(paths)


def sync_receipts(vault: Path, state: Path) -> dict:
    vault = vault.resolve(strict=True)
    state = state.expanduser().resolve()
    if state.is_relative_to(vault):
        raise ValueError("Choose a local state directory outside the vault.")
    state.mkdir(parents=True, exist_ok=True)
    database = state / "receipt-sync.sqlite3"
    if database.is_symlink() or (database.exists() and database.stat().st_nlink > 1):
        raise ValueError("The receipt database must be a local file in the state directory.")
    historical = historical_sources(state)
    with closing(sqlite3.connect(database, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        identity = os.path.normcase(str(vault))
        db.execute("INSERT OR IGNORE INTO settings VALUES ('vault', ?)", (identity,))
        if db.execute("SELECT value FROM settings WHERE key='vault'").fetchone()[0] != identity:
            raise ValueError("This state directory is already in use by another vault.")
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        imported, conflicts = discover(vault, db, historical)
        if not any(issue["source"] == "receipts" for issue in conflicts):
            conflicts.extend(project(vault, db, imported, historical))
    return {
        "status": "conflict" if conflicts else "succeeded",
        "receipts_imported": len(imported),
        "conflicts": conflicts,
    }
