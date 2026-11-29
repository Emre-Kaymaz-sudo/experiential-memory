"""Source-backed comparisons, appraisals and goal-cued recall for an experience vault."""

import sqlite3
import json
from datetime import date


LATEST = "9999-12-31"

# On statements these fields describe the ring/cue annotation, not the quoted speaker.
ANNOTATED = ("statements", "constructs", "placements", "appraisals")
AUTHOR = "TEXT NOT NULL DEFAULT 'curator' CHECK (author IN ('user','curator','model'))"
STATUS = "TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed','hypothesis','rejected'))"

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY NOT NULL, title TEXT NOT NULL, topic TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS statements (
    id TEXT PRIMARY KEY NOT NULL,
    episode_id TEXT NOT NULL REFERENCES episodes(id),
    quote TEXT NOT NULL, source TEXT NOT NULL,
    speaker TEXT NOT NULL CHECK (speaker IN ('user', 'model')),
    said_on TEXT NOT NULL, ring TEXT NOT NULL, cue TEXT,
    UNIQUE (id, episode_id)
);
CREATE TABLE IF NOT EXISTS constructs (
    id TEXT PRIMARY KEY NOT NULL,
    left_label TEXT NOT NULL, right_label TEXT NOT NULL,
    source_statement TEXT NOT NULL REFERENCES statements(id),
    CHECK (left_label <> right_label)
);
CREATE TABLE IF NOT EXISTS placements (
    id TEXT PRIMARY KEY NOT NULL,
    construct_id TEXT NOT NULL REFERENCES constructs(id),
    episode_id TEXT NOT NULL REFERENCES episodes(id),
    pole TEXT NOT NULL CHECK (pole IN ('left', 'right', 'neither')),
    source_statement TEXT NOT NULL,
    FOREIGN KEY (source_statement, episode_id) REFERENCES statements(id, episode_id)
);
CREATE TABLE IF NOT EXISTS appraisals (
    id TEXT PRIMARY KEY NOT NULL,
    episode_id TEXT NOT NULL REFERENCES episodes(id),
    dimension TEXT NOT NULL, value TEXT NOT NULL,
    source_statement TEXT NOT NULL,
    FOREIGN KEY (source_statement, episode_id) REFERENCES statements(id, episode_id),
    CHECK (dimension <> 'coping' OR value IN ('available', 'unavailable', 'unknown'))
);
CREATE INDEX IF NOT EXISTS statement_by_owner_date ON statements(speaker, said_on, episode_id);
CREATE INDEX IF NOT EXISTS placement_by_construct ON placements(construct_id, episode_id);
CREATE INDEX IF NOT EXISTS appraisal_by_dimension ON appraisals(episode_id, dimension);
"""

FIELDS = {
    "episodes": ("id", "title", "topic"),
    "statements": ("id", "episode_id", "quote", "source", "speaker", "said_on", "ring", "cue"),
    "constructs": ("id", "left_label", "right_label", "source_statement"),
    "placements": ("id", "construct_id", "episode_id", "pole", "source_statement"),
    "appraisals": ("id", "episode_id", "dimension", "value", "source_statement"),
}

ELIGIBLE = """
WITH eligible AS (
    SELECT * FROM statements WHERE speaker = 'user' AND said_on <= :as_of
)
"""


def open_store(path=":memory:"):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        db.executescript(SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            for table in ANNOTATED:
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, definition in (("author", AUTHOR), ("status", STATUS)):
                    if name not in columns:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    except Exception:
        db.close()
        raise
    return db


def _iso_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError(f"Expected an ISO date (YYYY-MM-DD), received {value!r}")
    return value


def load_dataset(db, data):
    """Import immutable rows. Untagged legacy rows are trusted curated demo input.

    An automatic annotator must identify itself with author='model'. Missing status
    on a model annotation means 'hypothesis'. Old stores contain no author history:
    only migrate known manually curated archives, otherwise rebuild from originals.
    """
    if unknown_tables := data.keys() - FIELDS.keys():
        raise ValueError(f"Unknown dataset tables: {sorted(unknown_tables)}")
    db.execute("SAVEPOINT import_dataset")
    try:
        for table, fields in FIELDS.items():
            if table in ANNOTATED:
                fields = (*fields, "author", "status")
            columns = ", ".join(fields)
            params = ", ".join("?" for _ in fields)
            insert = f"INSERT INTO {table} ({columns}) VALUES ({params}) ON CONFLICT(id) DO NOTHING"
            for record in data.get(table, ()):
                if unknown := record.keys() - set(fields):
                    raise ValueError(f"Unknown fields in {table}: {sorted(unknown)}")
                if table in ANNOTATED:
                    if "status" in record and "author" not in record:
                        raise ValueError(f"{table}.status requires an annotation author")
                    author = record.get("author", "curator")
                    status = record.get("status", "hypothesis" if author == "model" else "confirmed")
                    record = {**record, "author": author, "status": status}
                values = tuple(record[field] for field in fields)
                for field, value in zip(fields, values):
                    if field == "cue" and value is None:
                        continue
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(f"{table}.{field} must be nonempty text")
                if table == "statements":
                    _iso_day(record["said_on"])
                if db.execute(insert, values).rowcount == 0:
                    previous = db.execute(
                        f"SELECT {columns} FROM {table} WHERE id = ?", (record["id"],)
                    ).fetchone()
                    if tuple(previous) != values:
                        raise ValueError(f"Conflicting source record in {table}: {record['id']}")
    except BaseException:
        db.execute("ROLLBACK TO import_dataset")
        raise
    finally:
        db.execute("RELEASE import_dataset")


def _rows(db, query, as_of, **params):
    cursor = db.execute(ELIGIBLE + query, {"as_of": _iso_day(as_of), **params})
    return [dict(row) for row in cursor]


def related(db, anchor, construct_id=None, as_of=LATEST):
    """Compare by topic, or use the most recent documented placement on each side."""
    if construct_id is None:
        return _rows(db, """
            , visible AS (
                SELECT e.* FROM episodes e
                WHERE EXISTS (SELECT 1 FROM eligible s WHERE s.episode_id = e.id)
            )
            SELECT p.id AS episode_id, p.title, p.topic AS reason,
                   NULL AS source_statement, NULL AS quote, NULL AS source
            FROM visible a JOIN visible p ON a.topic = p.topic AND a.id <> p.id
            WHERE a.id = :anchor ORDER BY p.title, p.id
        """, as_of, anchor=anchor)

    return _rows(db, """
        , ranked AS (
            SELECT p.*, s.quote, s.source, c.left_label, c.right_label,
                   DENSE_RANK() OVER (
                       PARTITION BY p.episode_id ORDER BY s.said_on DESC
                   ) AS latest_day
            FROM placements p
            JOIN constructs c ON c.id = p.construct_id
            JOIN eligible origin ON origin.id = c.source_statement
            JOIN eligible s ON s.id = p.source_statement
            WHERE c.id = :construct
                AND c.author IN ('curator','user') AND c.status = 'confirmed'
                AND p.author IN ('curator','user') AND p.status = 'confirmed'
        ), agreed AS (
            SELECT episode_id, MIN(id) AS example_id FROM ranked WHERE latest_day = 1
            GROUP BY episode_id HAVING COUNT(DISTINCT pole) = 1
        ), chosen AS (
            SELECT r.* FROM ranked r JOIN agreed g ON g.example_id = r.id
        )
        SELECT e.id AS episode_id, e.title,
               CASE p.pole WHEN 'left' THEN p.left_label ELSE p.right_label END AS reason,
               p.source_statement, p.quote, p.source
        FROM chosen a JOIN chosen p ON p.pole = a.pole AND p.episode_id <> a.episode_id
        JOIN episodes e ON e.id = p.episode_id
        WHERE a.episode_id = :anchor AND a.pole <> 'neither'
        ORDER BY e.title, e.id
    """, as_of, anchor=anchor, construct=construct_id)


def coping(db, as_of=LATEST):
    """For every user-reported episode of tension, return the evidenced goal and coping state."""
    result = _rows(db, """
        , tension AS (
            SELECT episode_id, quote, source,
                   ROW_NUMBER() OVER (
                       PARTITION BY episode_id ORDER BY said_on DESC, id DESC
                   ) AS priority
            FROM eligible WHERE ring IN ('Affect', 'Duygulanım') AND cue IN ('tension', 'gerilim')
                AND author IN ('curator','user') AND status = 'confirmed'
        ), ranked AS (
            SELECT a.*, s.quote, s.source,
                   DENSE_RANK() OVER (
                       PARTITION BY a.episode_id, a.dimension ORDER BY s.said_on DESC
                   ) AS latest_day
            FROM appraisals a JOIN eligible s ON s.id = a.source_statement
            WHERE a.dimension IN ('coping', 'goal')
                AND a.author IN ('curator','user') AND a.status = 'confirmed'
        ), summary AS (
            SELECT episode_id, dimension, MIN(id) AS example_id, COUNT(DISTINCT value) AS n,
                   CASE WHEN COUNT(DISTINCT value) > 1 THEN
                       json_group_array(json_object('value', value, 'quote', quote, 'source', source,
                                                    'source_statement', source_statement))
                   END AS conflict
            FROM ranked WHERE latest_day = 1 GROUP BY episode_id, dimension
        ), resolved AS (
            SELECT g.episode_id, g.dimension, g.conflict,
                   CASE WHEN g.n = 1 THEN r.value END AS value,
                   CASE WHEN g.n = 1 THEN r.quote END AS quote,
                   CASE WHEN g.n = 1 THEN r.source END AS source
            FROM summary g JOIN ranked r ON g.example_id = r.id
        )
        SELECT e.id AS episode_id, e.title, t.quote AS affect_quote, t.source AS affect_source,
               COALESCE(c.value, 'unknown') AS state, c.quote AS evidence, c.source,
               g.value AS goal, g.quote AS goal_quote, g.source AS goal_source,
               c.conflict AS coping_conflict, g.conflict AS goal_conflict
        FROM tension t JOIN episodes e ON e.id = t.episode_id
        LEFT JOIN resolved c ON c.episode_id = e.id AND c.dimension = 'coping'
        LEFT JOIN resolved g ON g.episode_id = e.id AND g.dimension = 'goal'
        WHERE t.priority = 1
        ORDER BY e.title, e.id
    """, as_of)
    for item in result:
        item["conflicts"] = {}
        for dimension in ("coping", "goal"):
            encoded = item.pop(dimension + "_conflict")
            if encoded:
                item["conflicts"][dimension] = json.loads(encoded)
    return result


def recall(db, cues, as_of=LATEST):
    """Rank visible experiences by distinct explicitly marked cues. No archive writes."""
    cues = set(cues)
    rows = _rows(db, """
        SELECT e.id AS episode_id, e.title, s.quote, s.source,
               CASE WHEN s.author IN ('curator','user') AND s.status = 'confirmed'
                    THEN s.cue END AS cue
        FROM eligible s JOIN episodes e ON e.id = s.episode_id
        ORDER BY e.title, e.id, s.said_on, s.id
    """, as_of)
    entries = {}
    matched = set()
    for row in rows:
        episode_id, cue = row["episode_id"], row["cue"]
        if episode_id not in entries:
            entries[episode_id] = {
                "episode_id": episode_id, "title": row["title"],
                "hits": 0, "evidence": None, "source": None, "matches": [],
            }
        if cue is not None and cue in cues and (episode_id, cue) not in matched:
            entry = entries[episode_id]
            if entry["hits"] == 0:
                entry.update(evidence=row["quote"], source=row["source"])
            entry["matches"].append({"cue": cue, "quote": row["quote"], "source": row["source"]})
            entry["hits"] += 1
            matched.add((episode_id, cue))
    # Stable sorting preserves the title / ID tie-break from the query above.
    return sorted(entries.values(), key=lambda entry: -entry["hits"])
