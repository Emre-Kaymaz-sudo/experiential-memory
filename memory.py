"""Capture an experience or retrieve its evidence from a local Markdown vault."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from src.vault_kayit import kaydet
from src.vault_sorgu import sor
from src.receipt_sync import sync_receipts


MASTER_PROMPT = Path(__file__).resolve().parent / "prompts" / "master-prompt.md"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", required=True, type=Path, help="Existing vault directory")
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", aliases=["kaydet"], help="Save a message and its linked episode")
    capture.set_defaults(action="capture")
    capture.add_argument("--file", default="-", help="UTF-8 JSON file or - for stdin")
    query = commands.add_parser("recall", aliases=["sor"], help="Find passages that support an answer")
    query.set_defaults(action="recall")
    query.add_argument("question", help="Question in English or Turkish")
    query.add_argument("--project", default="deneyim-bellegi", help="Scope to this project")
    query.add_argument("--as-of", help="UTC date or ISO 8601 timestamp with time zone")
    sync = commands.add_parser("sync", help="Import missing receipts and reconcile their Markdown indexes")
    sync.set_defaults(action="sync")
    sync.add_argument("--state", required=True, type=Path, help="Device-local directory outside the vault")
    args = parser.parse_args(argv)

    try:
        vault = args.vault.expanduser().resolve(strict=True)
        if not vault.is_dir():
            raise ValueError("Vault must be an existing directory.")
        if args.action == "capture":
            raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
            result = kaydet(vault, json.loads(raw.decode("utf-8-sig")))
        elif args.action == "recall":
            result = sor(vault, args.question, as_of=args.as_of, project=args.project)
            result["master_prompt"] = MASTER_PROMPT.read_text(encoding="utf-8")
        else:
            result = sync_receipts(vault, args.state)
        status = 1 if result.get("status") == "conflict" else 0
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        result = {"status": "error", "error": str(exc)}
        status = 1

    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
