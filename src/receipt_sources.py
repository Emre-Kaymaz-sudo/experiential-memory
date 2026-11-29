"""Read managed Markdown receipts without modifying their source files."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re
import sqlite3

from src.vault_kayit import _safe


HARNESSES = ("codex", "claude", "antigravity", "hermes", "opencode", "omp", "manual")
MANAGED_NAME = re.compile(r" \([0-9a-f]{8}\)\.md$")


def receipt_source(event: dict) -> str:
    """Return the vault-relative filename used by the Markdown receipt writer."""
    day = str(event.get("created_at") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = "Tarihsiz"
    first_line = event["summary"].splitlines()[0].strip()
    title = re.split(r"[.!?;](?:\s|$)", first_line, maxsplit=1)[0]
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    title = re.sub(r"\s+", " ", title).strip(" .")
    if len(title) > 72:
        title = title[:72].rsplit(" ", 1)[0].strip(" .")
    short_id = sha256(event["event_id"].encode("utf-8")).hexdigest()[:8]
    return f"receipts/{day} - {title or 'Oturum kaydı'} ({short_id}).md"


def receipt_markdown(event: dict) -> str:
    """Render a managed receipt, including its original timestamp and session."""
    metadata = {
        "kind": "receipt", "event_id": event["event_id"], "harness": event["harness"],
        "refs": event["refs"], "visibility": "internal",
    }
    for key in ("created_at", "session"):
        if event.get(key):
            metadata[key] = event[key]
    return "---\n" + json.dumps(metadata, ensure_ascii=False, indent=2) + "\n---\n" + event["summary"] + "\n"


def _validate_event(vault, meta, body):
    if meta.get("visibility") != "internal" or meta.get("harness") not in HARNESSES:
        raise ValueError("Unsupported receipt visibility or harness")
    if not isinstance(meta.get("event_id"), str) or not meta["event_id"].strip():
        raise ValueError("Invalid receipt event ID")
    timestamp = meta.get("created_at")
    if (not isinstance(timestamp, str) or not re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ]", timestamp)
            or datetime.fromisoformat(timestamp).utcoffset() is None):
        raise ValueError("Receipt needs a timezone-aware timestamp")
    if "session" in meta and not (isinstance(meta["session"], str)
                                   and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", meta["session"])):
        raise ValueError("Invalid receipt session")
    refs = meta.get("refs")
    if not isinstance(refs, list) or not refs:
        raise ValueError("Receipt needs vault-relative references")
    for ref in refs:
        if (not isinstance(ref, str) or not ref or any(c in ref for c in "\\:\0")
                or PureWindowsPath(ref).anchor):
            raise ValueError("Invalid receipt reference")
        path = Path(ref)
        if path.as_posix() != ref or ".." in path.parts or not _safe(vault, path).is_file():
            raise ValueError("Missing or invalid receipt reference")
    summary = body.removesuffix("\n")
    if not summary.strip():
        raise ValueError("Empty receipt summary")
    event = {k: meta[k] for k in ("event_id", "harness", "refs", "created_at")}
    if "session" in meta:
        event["session"] = meta["session"]
    return dict(event, summary=summary)


def _read(vault, ref):
    path = _safe(vault, Path(ref))
    if not path.is_file():
        raise ValueError("Expected a regular receipt file")
    return path.read_bytes()


def discover(vault: Path, db: sqlite3.Connection, historical: set[str]) -> tuple[set[str], list[dict]]:
    """Insert valid missing events in the caller's transaction; quarantine disputed IDs."""
    vault = Path(vault).resolve(strict=True)
    try:
        files = sorted(path for path in _safe(vault, Path("receipts")).iterdir()
                       if path.suffix.lower() == ".md")
    except FileNotFoundError:
        return set(), []
    except (OSError, ValueError, RuntimeError) as exc:
        return set(), [{"source": "receipts", "reason": str(exc)}]

    known = {key: json.loads(data) for key, data in db.execute("SELECT id,payload FROM receipts")}
    known_files = {receipt_source(event): event for event in known.values()}
    candidates, disputed, conflicts = {}, set(), []
    for path in files:
        ref = path.relative_to(vault).as_posix()
        if ref in historical:
            continue
        candidate_id = None
        try:
            raw = _read(vault, ref)
            text = raw.decode("utf-8-sig")
            if text.startswith("---\r\n"):
                text = text.replace("\r\n", "\n")
            expected = known_files.get(ref)
            if expected is not None and text == receipt_markdown(expected):
                continue
            front, separator, body = text.partition("\n---\n")
            managed = expected is not None or MANAGED_NAME.search(path.name)
            if not (separator and front.startswith("---\n{")):
                if managed:
                    raise ValueError("Missing or changed receipt frontmatter")
                continue
            meta = json.loads(front[4:])
            if meta.get("kind") != "receipt":
                if managed:
                    raise ValueError("Missing or changed receipt kind")
                continue
            candidate_id = meta.get("event_id")
            event = _validate_event(vault, meta, body)
            if expected is not None or candidate_id in known:
                raise ValueError("Receipt differs from the existing event")
            if ref != receipt_source(event) or text != receipt_markdown(event):
                raise ValueError("Receipt filename or body differs from the managed format")
            if candidate_id in candidates:
                raise ValueError("Multiple receipt files claim the same event ID")
            candidates[candidate_id] = (ref, event, sha256(raw).digest())
        except (OSError, ValueError, RuntimeError) as exc:
            if isinstance(candidate_id, str):
                disputed.add(candidate_id)
            conflicts.append({"source": ref, "reason": str(exc)})

    imported = set()
    for event_id, (ref, event, digest) in candidates.items():
        if event_id in disputed:
            continue
        try:
            if sha256(_read(vault, ref)).digest() != digest:
                raise ValueError("Receipt changed during sync")
        except (OSError, ValueError, RuntimeError) as exc:
            conflicts.append({"source": ref, "reason": str(exc)})
            continue
        payload = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        db.execute("INSERT INTO receipts(id,payload) VALUES (?,?)", (event_id, payload))
        imported.add(ref)
    return imported, conflicts
