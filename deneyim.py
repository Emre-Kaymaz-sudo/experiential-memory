"""Capture an experience or retrieve its evidence from a local Markdown vault."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from src.vault_kayit import kaydet
from src.vault_sorgu import sor


MASTER_PROMPT = Path(__file__).resolve().parent / "prompts" / "master-prompt.md"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", required=True, type=Path, help="Existing vault directory")
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("kaydet", help="Write a message and its linked episode")
    capture.add_argument("--file", default="-", help="UTF-8 JSON file or - for stdin")
    query = commands.add_parser("sor", help="Retrieve a source-backed answer packet")
    query.add_argument("question", help="Question in Turkish")
    query.add_argument("--project", default="deneyim-bellegi", help="Scope to this project")
    query.add_argument("--as-of", help="UTC date or ISO 8601 timestamp with time zone")
    args = parser.parse_args(argv)

    try:
        vault = args.vault.expanduser().resolve(strict=True)
        if not vault.is_dir():
            raise ValueError("Vault must be an existing directory.")
        if args.command == "kaydet":
            raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
            result = kaydet(vault, json.loads(raw.decode("utf-8-sig")))
        else:
            result = sor(vault, args.question, as_of=args.as_of, project=args.project)
            result["master_prompt"] = MASTER_PROMPT.read_text(encoding="utf-8")
        status = 0
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        result = {"status": "error", "error": str(exc)}
        status = 1

    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
