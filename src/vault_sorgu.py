"""Build a read-only view of the managed Obsidian records for each query."""

from contextlib import closing
from datetime import date, datetime, time, timezone
from pathlib import Path
import re
import sqlite3

from src.kaynak_erisim import GENERIC_CUE, evidence, folded, intent, words
from src.metin_erisim import index, packet, ranks, terms
from src.not_dayanagi import add_document_evidence
from src.vault_kayit import LAYOUTS, SOURCE_ID, oku_kayit


MANAGED_IDS = {"source": SOURCE_ID, "episode": r"db-d-[0-9a-f]{24}",
               "interpretation": r"db-c-[0-9a-f]{24}"}
QUESTION_WORDS = {"neyi", "neye", "neyden", "niye", "nedendi", "neydi", "nerede",
                  "hakkında", "bunu", "benzer", "başka", "daha", "vardı", "var", "neler"}
COMPARE = re.compile(
    r"\b(?:similar(?:ity|ities|ly)?|compar(?:e|es|ing|ison)|(?:same|shared|common) (?:criterion|criteria|pattern|reason|approach)|"
    r"(?:other|another) (?:experience|decision|choice|situation)|what else|where else|in common)\b|"
    r"\b(?:benzer\w*|kıyasla\w*|karşılaştır\w*|(?:aynı|ortak) "
    r"(?:ölçü[tü]|kriter|nokta|yan|özellik|yön|ayrım)\w*|"
    r"başka (?:hangi |bir )?(?:deneyim|olay|karar|konu|durum|nerede)\w*)\b"
)
COMPARE_WORD = re.compile(
    r"(?:similar|compar|experienc|criteri|decision|shar|connect|appl|approach|situation|pattern)\w*|"
    r"same|common|else|other|another|also|like|uses?|used|both|across|"
    r"(?:benzer|karşılaştır|kıyasla|hangileri|deneyim|olay|ölçü[tü]|kriter|nokta)\w*|aynı|ortak"
)


def _instant(text):
    if not isinstance(text, str):
        raise ValueError("Expected an ISO timestamp with a timezone.")
    value = datetime.fromisoformat(text)
    if value.utcoffset() is None:
        raise ValueError("Expected an ISO timestamp with a timezone.")
    return value.astimezone(timezone.utc)


def _cutoff(as_of):
    if as_of is None:
        return None
    if isinstance(as_of, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of):
        return datetime.combine(date.fromisoformat(as_of), time.max, timezone.utc)
    return _instant(as_of)


def _in_scope(row, project):
    return (row.get("project") == project
            and row.get("visibility") == "private" and row.get("remote_allowed") is False
            and row.get("trusted") is not False
            and all(row.get(field) != "untrusted" for field in ("trust", "status", "kind")))


def _load(vault, project, cutoff):
    records = {kind: {} for kind in MANAGED_IDS}
    ambiguous = set()
    folders = ((kind, vault / layout.root / layer) for layout in LAYOUTS for kind, layer in layout.layers.items())
    for kind, folder in folders:
        try:
            if folder.resolve(strict=True) != folder or not folder.is_dir():
                continue
            files = sorted(folder.glob("db-*.md"))
        except (OSError, RuntimeError):
            continue
        for path in files:
            try:
                if (not re.fullmatch(MANAGED_IDS[kind], path.stem)
                        or path.resolve(strict=True) != path or not path.is_file()):
                    continue
                row = oku_kayit(path)
                if row["type"] != kind or not _in_scope(row, project):
                    continue
                created = _instant(row["created_at"])
                if cutoff is not None and created > cutoff:
                    continue
                if kind == "source":
                    sent = _instant(row["sent_at"])
                    if row["speaker"] != "user" or (cutoff is not None and sent > cutoff):
                        continue
                key = row["id"]
                if key in records[kind]:
                    ambiguous.add((kind, key))
                else:
                    records[kind][key] = dict(row, path=path.relative_to(vault).as_posix(), layout=folder.parent)
            except (OSError, ValueError, KeyError, RuntimeError):
                # An incomplete sync, a foreign note or an unsupported record has no evidence.
                continue
    for kind, key in ambiguous:
        del records[kind][key]
    return records


def _latest_sources(records):
    by_message = {}
    for row in records.values():
        key = (row["thread_id"], row["message_id"])
        newest = by_message.setdefault(key, [])
        if newest:
            current, previous = _instant(row["created_at"]), _instant(newest[0]["created_at"])
            if current < previous:
                continue
            if current > previous:
                newest.clear()
        newest.append(row)
    # Equal-time revisions are ambiguous. Do not attribute either text to the user.
    return {rows[0]["id"]: rows[0] for rows in by_message.values() if len(rows) == 1}


def _members(episode, sources, cutoff):
    result = set()
    for key in episode["source_ids"]:
        if key not in sources or sources[key]["layout"] != episode["layout"]:
            continue
        try:
            added = _instant(episode["source_added_at"][key])
        except (KeyError, ValueError):
            continue
        if cutoff is None or added <= cutoff:
            result.add(key)
    return result


def _source_info(row):
    if row.get("source_kind") == "note_passage":
        return {key: row[key] for key in ("id", "source_kind", "path", "line", "heading", "ref")} | {
            "quote": row["text"], "anchor": row["heading"], "speaker": None, "sent_at": None,
            "thread_id": None, "message_id": None, "recorded_at": None,
        }
    anchor = row["anchor"]
    return {
        "id": row["id"], "source_kind": "user_message", "quote": row["text"], "path": row["path"], "anchor": anchor,
        "ref": f"{row['path']}#^{anchor}", "thread_id": row["thread_id"],
        "message_id": row["message_id"], "speaker": row["speaker"],
        "sent_at": row["sent_at"], "recorded_at": row["created_at"],
    }


def _topic_terms(question, comparison):
    return {term for word in words(folded(question))
            if word not in QUESTION_WORDS and not GENERIC_CUE.fullmatch(word)
            and not (comparison and COMPARE_WORD.fullmatch(word))
            for term in terms(word)}


def _search(topic, sources, episodes, readings, question):
    if not topic or not sources:
        return []
    titles = [(row["title"], keys) for row, keys in episodes.values()]
    titles.extend((row["title"], row["source_ids"]) for row in readings
                  if "title" in row and row["title"] != episodes[row["episode_id"]][0]["title"])
    documents = {
        "raw": [(row["text"], [key]) for key, row in sources.items()],
        "episodes": titles,
        "readings": [(" ".join((row["text"], row["ring"], row.get("criterion") or "")),
                      row["source_ids"]) for row in readings],
    }
    query = " OR ".join(f'"{term}"' for term in sorted(topic))
    with closing(sqlite3.connect(":memory:")) as db:
        rankings = {}
        for name, docs in documents.items():
            index(db, name, docs)
            rankings[name] = ranks(db, name, docs, query)

    # A title identifies an event. Inside that event give the floor to the actual
    # matching message; the title alone does not implicate all of its neighbours.
    title_hits = rankings["episodes"]
    raw_hits = rankings["raw"]
    explained = set()
    for _, members in episodes.values():
        if members.intersection(raw_hits):
            explained.update(members.difference(raw_hits))
    title_ranks = {key: rank for key, rank in title_hits.items() if key not in explained}
    # Looking up an exact graph title should always reach its cited note.
    # An attachment may have a more specific title than the parent episode.
    query_title = folded(question.strip())
    named = {key for row in readings if row.get("title") and folded(row["title"]) == query_title
             for key in row["source_ids"]}
    if named:
        ranked = packet([raw_hits, title_ranks, rankings["readings"]], limit=len(sources))
        first = [key for key in ranked if key in named]
        first.extend(sorted(named.difference(first)))
        return (first + [key for key in ranked if key not in named])[:4]
    return packet([raw_hits, title_ranks, rankings["readings"]])


def _reason_candidate(quote, topic):
    # Bind the topic and the reason to the same clause. When an action has a
    # causal postscript, the requested action must occur before that postscript.
    for clause in re.split(r"(?<=[.!?;])\s+|[\r\n]+|\s+(?:but|however|ama|oysa|ancak)\s+", folded(quote)):
        if evidence(clause, "reason"):
            action = re.split(r"\b(?:because|so that|[ıi]n order to|so [iı] could|çünkü|zira)\b", clause, maxsplit=1)[0]
            if topic and topic.issubset(terms(action)):
                return True
    return False


def _reading_info(row, sources):
    reading = {key: row[key] for key in ("id", "episode_id", "text", "ring", "author",
                                         "status", "created_at", "path", "source_ids")}
    reading["evidence"] = [_source_info(sources[key]) for key in row["source_ids"]]
    reading["source_refs"] = [s["ref"] for s in reading["evidence"]]
    if row.get("criterion"):
        reading["criterion"] = row["criterion"]
    return reading


def _matching_episodes(hits, episodes):
    matches = []
    for key, (episode, members) in episodes.items():
        source_ids = [hit for hit in hits if hit in members]
        if source_ids:
            matches.append({"episode_id": key, "title": episode["title"],
                            "path": episode["path"], "source_ids": source_ids})
            if "ref" in episode:
                matches[-1]["ref"] = episode["ref"]
    return sorted(matches, key=lambda ep: hits.index(ep["source_ids"][0]))


def _related_experiences(matches, episodes, readings, sources):
    by_criterion, by_episode = {}, {}
    for reading in readings:
        if reading.get("criterion"):
            by_criterion.setdefault(reading["criterion"], []).append(reading)
            by_episode.setdefault(reading["episode_id"], []).append(reading)

    def side(reading):
        ep = episodes[reading["episode_id"]][0]
        return {"episode_id": ep["episode_id"], "title": ep["title"], "path": ep["path"],
                "interpretation": _reading_info(reading, sources)}

    related, seen = [], set()
    # Start only with events that the query actually found. A peer may use
    # entirely different vocabulary; the two recorded criterion labels must agree.
    for matched in matches:
        a = matched["episode_id"]
        for anchor in by_episode.get(a, ()):
            criterion = anchor["criterion"]
            for peer in by_criterion[criterion]:
                b = peer["episode_id"]
                pair = (criterion, *sorted((a, b)))
                if a == b or pair in seen or anchor["source_ids"][0] == peer["source_ids"][0]:
                    continue
                seen.add(pair)
                related.append({"criterion": criterion, "author": "model", "status": "hypothesis",
                                "left": side(anchor), "right": side(peer)})
                if len(related) == 4:
                    return related
    return related


def sor(vault: Path, question: str, as_of: str | None = None,
        project: str = "deneyim-bellegi") -> dict:
    """Return cited messages, linked hypotheses and candidates for an explicit reason.

    as_of accepts an inclusive UTC date or a timestamp with an offset. A reason
    candidate must name its subject in the same clause as a causal expression.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("A nonempty question is required.")
    cutoff = _cutoff(as_of)
    vault = Path(vault).resolve()
    data = _load(vault, project, cutoff)
    sources = _latest_sources(data["source"])
    episodes = {row["episode_id"]: (row, _members(row, sources, cutoff))
                for row in data["episode"].values()}
    readings = []
    for row in data["interpretation"].values():
        episode = episodes.get(row["episode_id"])
        if (row["author"] == "model" and row["status"] == "hypothesis" and episode
                and row["layout"] == episode[0]["layout"]
                and row["source_ids"] and row["source_ids"][0] in episode[1]
                and all(key in sources and sources[key]["layout"] == row["layout"] for key in row["source_ids"])):
            readings.append(row)
    if cutoff is None and project == "deneyim-bellegi":
        add_document_evidence(vault, sources, episodes, readings)
    comparison = bool(COMPARE.search(folded(question)))
    topic = _topic_terms(question, comparison)
    hits = _search(topic, sources, episodes, readings, question)
    results = [_source_info(sources[key]) for key in hits]
    matches = _matching_episodes(hits, episodes)
    interpretations = [_reading_info(row, sources) for row in readings
                       if set(row["source_ids"]).intersection(hits)]
    related = _related_experiences(matches, episodes, readings, sources) if comparison else []
    reason_status, reason_sources, note_reason_sources = None, [], []
    if intent(folded(question)) == "reason":
        for key in hits:
            row = sources[key]
            if _reason_candidate(row["text"], topic):
                candidates = note_reason_sources if row.get("source_kind") == "note_passage" else reason_sources
                candidates.append(key)
        reason_status = "possible_explicit_evidence" if reason_sources else "unknown"
    return {"question": question, "as_of": as_of, "project": project, "sources": results,
            "interpretations": interpretations, "reason_status": reason_status,
            "reason_sources": reason_sources, "note_reason_sources": note_reason_sources,
            "episodes": matches, "related_experiences": related}
