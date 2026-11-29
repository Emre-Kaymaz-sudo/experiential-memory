"""Read the graph's private document registry and verify its excerpts against live notes."""

import hashlib
import json
from pathlib import Path
import re

from src.vault_kayit import LAYERS, ROOT, _safe


REGISTRY = ROOT / "Not kaynaklı deneyimler.md"
FRONT = re.compile(r"\A---\n(.*?)\n---(?:\n|$)", re.DOTALL)
BLOCK = re.compile(r"^```json deneyim-belge-dizini\n(.*?)^```[ \t]*$", re.M | re.S)
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*$", re.M)
RINGS = {"Duygulanım", "Bellek ve çağrışım", "Sezgi", "Değer biçme", "Düşünme", "Duyum",
         "Bellek", "Çağrışım", "Öznel bileşen"}


def _read_note(vault, path):
    text = _safe(vault, path).read_text(encoding="utf-8-sig")
    head = FRONT.match(text)
    if not head:
        if text.startswith("---\n"):
            raise ValueError("Eksik not üstbilgisi")
        return {}, text, 0
    properties = {}
    for line in head[1].splitlines():
        key, sep, value = line.partition(":")
        if sep and key in {"project", "visibility", "remote_allowed", "trust", "trusted", "status", "kind"}:
            if key in properties:
                raise ValueError("Yinelenen not özelliği")
            properties[key] = value.strip().strip("\"'").casefold()
    if (properties.get("trust", "trusted") != "trusted" or properties.get("trusted", "true") != "true"
            or any(properties.get(key) == "untrusted" for key in ("kind", "status", "visibility"))):
        raise ValueError("Güvenilmeyen not")
    return properties, text[head.end():], head[0].count("\n")


def _registry(vault):
    props, body, _ = _read_note(vault, REGISTRY)
    if (props.get("project") != "deneyim-bellegi" or props.get("visibility") != "private"
            or props.get("remote_allowed") != "false"):
        return []
    match = BLOCK.search(body)
    entries = json.loads(match[1]) if match else None
    return entries if isinstance(entries, list) else []


def _source_path(name):
    if not isinstance(name, str) or any(c in name for c in "\\:\x00"):
        return None
    path = Path(name)
    if (path.anchor or path.suffix.lower() != ".md" or path == REGISTRY
            or any(part.startswith(".") for part in path.parts)
            or (path.parent.parent == ROOT and path.parent.name in LAYERS.values()
                and path.name.startswith("db-"))):
        return None
    return path


def _passage(vault, item, cache):
    if not isinstance(item, dict):
        return None
    path = _source_path(item.get("path"))
    excerpt = item.get("excerpt")
    if not path or not isinstance(excerpt, str) or not excerpt.strip():
        return None
    if path not in cache:
        try:
            cache[path] = _read_note(vault, path)
        except (OSError, ValueError, RuntimeError):
            cache[path] = None
    if cache[path] is None:
        return None
    _, body, offset = cache[path]
    pos = body.find(excerpt)
    if pos < 0:
        return None
    heading = item.get("heading")
    # A stale heading may no longer point to this passage. Keep its actual file
    # and line number in that case. For repeated text, prefer the named section.
    valid_heading = isinstance(heading, str) and heading.strip() and not re.search(r"[|\[\]\r\n]", heading)
    anchor = None
    if valid_heading:
        first = pos
        while pos >= 0:
            headings = list(HEADING.finditer(body, 0, pos))
            if headings and headings[-1][1].strip() == heading:
                anchor = heading
                break
            pos = body.find(excerpt, pos + len(excerpt))
        if pos < 0:
            pos = first
    ref = path.as_posix()
    identity = json.dumps([ref, excerpt], ensure_ascii=False).encode("utf-8")
    return {"id": "belge-k-" + hashlib.sha256(identity).hexdigest()[:24],
            "source_kind": "note_passage", "path": ref, "text": excerpt, "heading": anchor,
            "line": offset + body.count("\n", 0, pos) + 1, "ref": ref + ("#" + anchor if anchor else "")}


def add_document_evidence(vault, sources, episodes, readings):
    """Extend one current local view. Registry entries have no historical timestamps."""
    try:
        entries = _registry(vault)
    except (OSError, ValueError, RuntimeError):
        return
    cache, used = {}, set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key, title, reading, ring = (entry.get(k) for k in ("id", "title", "reading", "ring"))
        if (not isinstance(key, str) or not re.fullmatch("[a-z0-9-]+", key) or key in used
                or not isinstance(title, str) or not title.strip()
                or not isinstance(reading, str) or not reading.strip()
                or not isinstance(ring, str) or ring not in RINGS or not isinstance(entry.get("sources"), list)):
            continue
        existing = entry.get("episode")
        if existing is not None and (not isinstance(existing, str) or existing not in episodes):
            continue
        episode_id = existing or "belge:" + key
        if existing is None and episode_id in episodes:
            continue
        verified = [_passage(vault, item, cache) for item in entry["sources"]]
        evidence = {row["id"]: row for row in verified if row}
        if not evidence:
            continue
        used.add(key)
        sources.update(evidence)
        registry_path = REGISTRY.as_posix()
        if existing is None:
            episodes[episode_id] = ({"episode_id": episode_id, "title": title, "path": registry_path,
                                     "ref": registry_path + "#" + title}, set())
        episodes[episode_id][1].update(evidence)
        # A removed passage no longer supports its interpretation. Other verified
        # passages may still document the choice and remain searchable.
        if all(verified):
            readings.append({"id": "belge-y-" + key, "episode_id": episode_id, "title": title, "text": reading,
                             "ring": ring, "author": "model", "status": "hypothesis", "created_at": None,
                             "path": registry_path, "source_ids": list(evidence)})
