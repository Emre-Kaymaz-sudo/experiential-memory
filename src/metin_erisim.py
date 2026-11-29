"""Lexical retrieval and reciprocal rank fusion for the blind evaluation.

Only document text enters the BM25 indexes. Ties share a rank within each
index. Equal-weight reciprocal rank fusion (k=60) returns up to four distinct
sources, breaking ties by best individual rank and then by source ID.
"""

import re
import sqlite3
import unicodedata
from contextlib import closing
from fractions import Fraction


STOP_WORDS = frozenset(
    "acaba ait ama ancak bana bazı ben benim beni bir bize bu bunu burada da daha "
    "de diye en gibi hangi hatırlıyor hem her için ile ilgili ise kaç kadar ki kim "
    "mı mi mu mü nasıl ne neden nedir niçin o olan olarak sonra şu ve veya ya "
    "yani a an and are as at be by did do does for from had has have how i ı in "
    "is it its me my of on or our that the their them these this those to was "
    "we were what when where which who why with would you your".split()
)
TURKISH_I = str.maketrans({"I": "ı", "İ": "i"})


def terms(text):
    """Index words with Turkish-aware case folding and fixed five-character prefixes."""
    folded = unicodedata.normalize("NFC", text).translate(TURKISH_I).lower()
    return [word[:5].replace("ı", "i") for word in re.findall(r"[^\W_]+", folded)
            if word not in STOP_WORDS]


def field(row, name, where):
    value = row.get(name) if isinstance(row, dict) else None
    if not isinstance(value, str) or (name == "id" and not value.strip()):
        raise ValueError(f"{where}: invalid field {name}")
    return value


def identified(rows, filename):
    result = {}
    for line, row in enumerate(rows, start=1):
        where = f"{filename}[{line}]"
        key = field(row, "id", where)
        if key in result:
            raise ValueError(f"{where}: duplicate ID")
        result[key] = field(row, "text", where)
    return result


def linked_documents(rows, sources, filename):
    documents = []
    for line, row in enumerate(rows, start=1):
        where = f"{filename}[{line}]"
        text = field(row, "text", where)
        refs = row.get("sources")
        if not isinstance(refs, list) or not refs:
            raise ValueError(f"{where}: sources must be a nonempty list")
        if any(not isinstance(ref, str) or ref not in sources for ref in refs):
            raise ValueError(f"{where}: unknown source ID")
        documents.append((text, sorted(set(refs))))
    return documents


def index(db, name, documents):
    # Table names come from fixed internal constants.
    db.execute(f"CREATE VIRTUAL TABLE {name} USING fts5(body, "
               "tokenize='unicode61 remove_diacritics 0')")
    db.executemany(f"INSERT INTO {name}(body) VALUES (?)",
                   ((" ".join(terms(text)),) for text, _ in documents))


def ranks(db, name, documents, query):
    if not query:
        return {}
    matches = db.execute(f"SELECT rowid, bm25({name}) FROM {name} "
                         f"WHERE {name} MATCH ? ORDER BY 2, rowid", (query,))
    best = {}
    previous_score = None
    for position, (rowid, score) in enumerate(matches, start=1):
        if score != previous_score:
            rank = position
            previous_score = score
        for source_id in documents[rowid - 1][1]:
            best.setdefault(source_id, rank)
    return best


def packet(rankings, limit=4):
    scores, best = {}, {}
    for ranking in rankings:
        for source_id, rank in ranking.items():
            scores[source_id] = scores.get(source_id, 0) + Fraction(1, 60 + rank)
            best[source_id] = min(best.get(source_id, rank), rank)
    return sorted(scores, key=lambda key: (-scores[key], best[key], key))[:limit]


def generate_packets(source_rows, query_rows, wiki_rows, layer_rows):
    sources = identified(source_rows, 'sources.json')
    queries = identified(query_rows, 'queries.json')
    documents = {
        "raw": [(text, [key]) for key, text in sources.items()],
        "wiki": linked_documents(wiki_rows, sources, 'wiki.json'),
        "layer": linked_documents(layer_rows, sources, 'layer.json'),
    }
    result = {}
    with closing(sqlite3.connect(":memory:")) as db:
        for name, docs in documents.items():
            index(db, name, docs)
        for key, text in queries.items():
            query = " OR ".join(f'"{term}"' for term in sorted(set(terms(text))))
            raw, wiki, layer = [ranks(db, name, docs, query)
                                for name, docs in documents.items()]
            result[key] = {"A": packet([raw]), "B": packet([raw, wiki]),
                           "C": packet([raw, wiki, layer])}
    return result
