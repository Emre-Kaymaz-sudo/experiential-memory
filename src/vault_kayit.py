"""Write local source, episode and hypothesis notes; read them with oku_kayit().

db_record is a single JSON-valued YAML property. The visible managed text is
verified against it. User annotations can follow the generated note. Episodes
acquire dated source links by append; original quotes and hypotheses are immutable.
"""

import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple


class Layout(NamedTuple):
    root: Path
    layers: dict
    anchor: str

    def relative(self, kind, record_id):
        return self.root / self.layers[kind] / (record_id + ".md")

    def link(self, kind, record_id, label):
        path = self.relative(kind, record_id).with_suffix("").as_posix()
        anchor = "#^" + self.anchor if kind == "source" else ""
        return f"[[{path}{anchor}|{label}]]"


ENGLISH = Layout(Path("notes/Experience Memory"),
                 {"source": "Sources", "episode": "Episodes", "interpretation": "Interpretations"}, "message")
LEGACY = Layout(Path("notes/Kendimi Tanıma"),
                {"source": "Kaynaklar", "episode": "Deneyimler", "interpretation": "Çıkarımlar"}, "mesaj")
LAYOUTS = (ENGLISH, LEGACY)
SOURCE_ID = r"db-k-[0-9a-f]{24}-[0-9a-f]{24}"


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(*parts):
    return hashlib.sha256(_json(parts).encode("ascii")).hexdigest()[:24]


def _required(obj, key, single_line=False):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"{key} must be nonempty text")
    if single_line and (len(value.splitlines()) != 1 or any(ord(c) < 32 for c in value)):
        raise ValueError(f"{key} must fit on one line")
    return value


def _key(obj, key):
    value = _required(obj, key, single_line=True)
    if value in {".", ".."} or any(c in value for c in "/\\"):
        raise ValueError(f"{key} cannot be a file path")
    return value


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO 8601 timestamp with a timezone")
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone")
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _id(record):
    project = record["project"]
    if record["type"] == "source":
        identity = _hash(project, record["thread_id"], record["message_id"])
        version = _hash(record["speaker"], record["sent_at"], record["text"])
        return f"db-k-{identity}-{version}"
    if record["type"] == "episode":
        return "db-d-" + _hash(project, record["episode_id"])
    return "db-c-" + _hash(project, record["episode_id"], record["interpretation_id"], record["source_ids"])


def _safe(vault, relative):
    path = vault
    for part in relative.parts:
        path = path / part
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError(f"Linked record path: {relative}")
    if not path.resolve().is_relative_to(vault):
        raise ValueError("Record is outside the vault")
    if path.is_file() and path.stat().st_nlink > 1:
        raise ValueError("Record has multiple hard links")
    return path


def _write_layout(vault, records):
    roots = [layout for layout in LAYOUTS if _safe(vault, layout.root).is_dir()]
    if len(roots) < 2:
        return roots[0] if roots else ENGLISH
    # Keep existing evidence and episode links together in a mixed vault.
    targets = [(record["type"], record["id"]) for record in records]
    if len(records) == 3:
        targets.extend(("source", key) for key in records[2]["source_ids"])
    owners = [layout for layout in roots
              if any(_safe(vault, layout.relative(kind, key)).exists() for kind, key in targets)]
    if len(owners) > 1:
        raise ValueError("This capture references records in both vault layouts")
    return owners[0] if owners else ENGLISH


def _quoted(text):
    # Display literal Markdown without allowing a user message to embed other notes.
    fence = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join("> " + line for line in [fence, *lines, fence])


def _inline_code(text):
    fence = "`" * (1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{fence} {text} {fence}"


_LEGACY_LABELS = {
    "User message": "Kullanıcı mesajı", "Speaker": "Konuşmacı", "User": "Kullanıcı",
    "Chat ID": "Sohbet kimliği", "Message ID": "Mesaj kimliği", "Sent at": "Gönderim zamanı",
    "Experience record": "Deneyim kaydı", "Linked user messages": "İlişkilendirilen kullanıcı mesajları",
    "Model interpretation · hypothesis": "Model yorumu · hipotez", "Function": "İşlev",
    "Criterion": "Ölçüt", "Related experience": "İlgili deneyim", "Evidence": "Dayanak",
}


def _body(record, layout, *, legacy=False):
    # Only the labels vary. Stored quotes, titles, criteria and links are literal data.
    def label(name):
        return _LEGACY_LABELS[name] if legacy else name

    if record["type"] == "source":
        return (f"# {label('User message')}\n\n**{label('Speaker')}** · {label('User')}\n\n"
                f"**{label('Chat ID')}** · {_inline_code(record['thread_id'])}\n\n"
                f"**{label('Message ID')}** · {_inline_code(record['message_id'])}\n\n"
                f"**{label('Sent at')}** · {record['sent_at']}\n\n{_quoted(record['text'])}\n\n^{layout.anchor}\n")
    if record["type"] == "episode":
        return f"# {record['title']}\n\n**{label('Experience record')}** · {label('Linked user messages')}\n"
    episode = _id({"type": "episode", **{k: record[k] for k in ("project", "episode_id")}})
    body = (f"# {label('Model interpretation · hypothesis')}\n\n{_quoted(record['text'])}\n\n"
            f"**{label('Function')}** · {record['ring']}\n")
    if "criterion" in record:
        body += f"\n**{label('Criterion')}** · {record['criterion']}\n"
    links = [layout.link("source", key, f"{label('Evidence')} {i}") for i, key in enumerate(record["source_ids"], 1)]
    return body + "\n" + layout.link("episode", episode, label("Related experience")) + "\n\n" + " · ".join(links) + "\n"


def _properties(record):
    props = {"id": record["id"], "kind": "note", "project": record["project"],
             "visibility": "private", "remote_allowed": False}
    if record["type"] == "interpretation":
        props.update(author="model", status="hypothesis")
    return props


def _render(record, layout):
    header = {**_properties(record), "db_record": record}
    return "---\n" + "".join(f"{k}: {_json(v)}\n" for k, v in header.items()) + "---\n" + _body(record, layout)


def _members(body, layout):
    prefix = re.escape((layout.root / layout.layers["source"]).as_posix() + "/")
    pattern = (r"^- \[\[" + prefix + "(" + SOURCE_ID + r")#\^" + layout.anchor
               + r"\|(?:User message|Kullanıcı mesajı)\]\] %%db-member ([0-9TZ:.-]+)%%$")
    return re.findall(pattern, body, re.MULTILINE)


def oku_kayit(path: Path) -> dict:
    """Read an intact managed Markdown note. Unmanaged or edited records raise ValueError."""
    path = Path(path).absolute()
    layout = next((item for item in LAYOUTS if path.parent.name in item.layers.values()
                   and path.parent.parent.parts[-len(item.root.parts):] == item.root.parts), None)
    if layout is None:
        raise ValueError("Path is outside the managed record directory")
    supplied_root = path.parents[len(layout.root.parts) + 1]
    vault = supplied_root.resolve()
    path = _safe(vault, path.relative_to(supplied_root))
    content = path.read_text(encoding="utf-8-sig")
    head, sep, body = content.partition("\n---\n")
    if not sep or not head.startswith("---\n"):
        raise ValueError(f"Invalid record header: {path.name}")
    # Only inspect our properties. Additional user-managed frontmatter is preserved.
    header = {}
    known = {"id", "kind", "project", "visibility", "remote_allowed", "db_record",
             "author", "status", "trust", "trusted"}
    for line in head.splitlines()[1:]:
        key, colon, value = line.partition(":")
        if colon and key in known:
            if key in header:
                raise ValueError(f"Duplicate property: {key}")
            try:
                header[key] = json.loads(value.strip())
            except json.JSONDecodeError:
                header[key] = value.strip()
    try:
        if (header.get("trust", "trusted") != "trusted" or header.get("trusted", True) is not True
                or header.get("status") == "untrusted"):
            raise ValueError(f"Untrusted record: {path.name}")
        record = header["db_record"]
        kind = record["type"]
        if (_id(record) != record["id"] or path.stem != record["id"] or path.parent.name != layout.layers[kind]
                or record["schema"] != 1 or any(header.get(k) != v for k, v in _properties(record).items())
                or header["remote_allowed"] is not False
                or not any(body.startswith(_body(record, layout, legacy=legacy)) for legacy in (False, True))):
            raise ValueError(f"Managed record has been edited: {path.name}")
        _utc(record["created_at"])
        if kind == "interpretation" and (record["author"], record["status"]) != ("model", "hypothesis"):
            raise ValueError("Invalid interpretation author or status")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"Invalid experience record: {path.name}") from exc
    result = {**record, "visibility": header["visibility"], "remote_allowed": header["remote_allowed"]}
    if kind == "source":
        result.update(anchor=layout.anchor, source_ref=path.relative_to(vault).as_posix() + "#^" + layout.anchor)
    if kind == "episode":
        members = {}
        for source, added_at in _members(body, layout):
            members.setdefault(source, _utc(added_at))
        result.update(source_ids=list(members), source_added_at=members)
    return result


def _source_ids(spec, source_id):
    extra = spec.get("evidence", [])
    if not isinstance(extra, list) or any(not isinstance(s, str) or not re.fullmatch(SOURCE_ID, s) for s in extra):
        raise ValueError("evidence must be a list of existing source IDs")
    return [source_id, *sorted(set(extra) - {source_id})]


def _record(kind, project, created_at, **fields):
    record = dict(schema=1, type=kind, project=project, created_at=created_at, **fields)
    record["id"] = _id(record)
    return record


def _records(data, timestamp):
    project = _key({"project": data.get("project", "deneyim-bellegi")}, "project")
    msg, ep = data.get("source"), data.get("episode")
    if not isinstance(msg, dict) or not isinstance(ep, dict):
        raise ValueError("source and episode are required")
    if msg.get("speaker") != "user":
        raise ValueError("The source speaker must be the user")
    source = _record("source", project, timestamp, thread_id=_key(msg, "thread_id"),
                     message_id=_key(msg, "message_id"), sent_at=_utc(msg.get("sent_at")),
                     speaker="user", text=_required(msg, "text"))
    episode = _record("episode", project, timestamp, episode_id=_key(ep, "id"),
                      title=_required(ep, "title", single_line=True))
    records = [source, episode]
    if "interpretation" in data and data["interpretation"] is not None:
        spec = data["interpretation"]
        if not isinstance(spec, dict):
            raise ValueError("interpretation must be an object")
        if spec.get("author", "model") != "model" or spec.get("status", "hypothesis") != "hypothesis":
            raise ValueError("Model interpretations must be recorded as hypotheses")
        criterion = {"criterion": _required(spec, "criterion", True)} if "criterion" in spec else {}
        records.append(_record("interpretation", project, timestamp, episode_id=episode["episode_id"],
                               interpretation_id=_key(spec, "id"), text=_required(spec, "text"),
                               ring=_required(spec, "ring", True), author="model", status="hypothesis",
                               source_ids=_source_ids(spec, source["id"]), **criterion))
    return records


@contextmanager
def _lock(path):
    # The OS releases the lock when a writer exits, including process crashes.
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def _create(path, contents):
    # Publish a fully flushed file without overwriting a user-created name collision.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".db-", suffix=".tmp", delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(contents.encode("utf-8"))
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            temp.close()
            staged.unlink(missing_ok=True)
            raise
    try:
        if os.name == "nt":
            os.rename(staged, path)
        else:
            os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def kaydet(vault: Path, data: dict) -> dict:
    """Materialize a turn, returning vault-relative paths and a permanent source block reference."""
    if not isinstance(data, dict):
        raise ValueError("The record must be an object")
    vault = Path(vault).resolve(strict=True)
    timestamp = _utc(data.get("recorded_at", datetime.now(timezone.utc).isoformat()))
    records = _records(data, timestamp)
    source, episode = records[:2]
    layout = _write_layout(vault, records)
    paths = {r["type"]: _safe(vault, layout.relative(r["type"], r["id"])) for r in records}
    lock_path = _safe(vault, layout.root / ".db-kayit.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _lock(lock_path):
        # Validate all existing evidence and immutable content before materializing any part.
        existing = {}
        for r in records:
            path = paths[r["type"]]
            if path.exists():
                old = oku_kayit(path)
                if any(old[k] != v for k, v in r.items() if k != "created_at"):
                    raise ValueError(f"Conflicting record with the same ID: {path.name}")
                existing[r["type"]] = old
        if len(records) == 3:
            for key in records[2]["source_ids"][1:]:
                evidence_path = _safe(vault, layout.relative("source", key))
                if not evidence_path.is_file() or oku_kayit(evidence_path)["project"] != source["project"]:
                    raise ValueError(f"Valid source missing from this project: {key}")
        line = f"- {layout.link('source', source['id'], 'User message')} %%db-member {timestamp}%%\n"
        for r in records:
            kind = r["type"]
            path = paths[kind]
            if kind not in existing:
                path.parent.mkdir(parents=True, exist_ok=True)
                _create(path, _render(r, layout) + ("\n" + line if kind == "episode" else ""))
            elif kind == "episode" and source["id"] not in existing[kind]["source_ids"]:
                # Only append; keep all concurrent external annotations and earlier bytes.
                with path.open("ab") as stream:
                    stream.write(("\n" + line).encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
    result = {kind + "_path": path.relative_to(vault).as_posix() for kind, path in paths.items()}
    result.update(source_id=source["id"], source_ref=result["source_path"] + "#^" + layout.anchor)
    if len(records) == 3:
        result["interpretation_id"] = records[2]["id"]
    return result
