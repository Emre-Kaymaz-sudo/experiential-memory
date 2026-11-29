"""Query-conditioned retrieval over quoted user messages.

Chat titles locate an episode. A linked summary can nominate a message, but
only its original text supplies evidence for a reason, purpose or format.
The rules recognize explicit English and Turkish constructions. Implicit motives, other
languages and paraphrases outside these constructions may be missed.
"""

from contextlib import closing
import re
import sqlite3
import unicodedata

from src.metin_erisim import (
    STOP_WORDS, TURKISH_I, identified, index, linked_documents, packet, ranks, terms,
)


def folded(text):
    return unicodedata.normalize("NFC", text).translate(TURKISH_I).lower()


# Discourse functions, independent of the subjects and identities in the archive.
WHY = re.compile(r"\b(?:why|what made me|neden|niye|niçin|ne için|hangi (?:sebeple|amaçla))\b")
PURPOSE = re.compile(r"\b(?:reason|purpose|motivation|rationale|ama[çc]|hedef|sebep|sebeb|gerekçe|motivasyon|maksat|maksad)\w*")
UTILITY = re.compile(
    r"\b(?:what use|what benefit|when (?:is|was) .{1,50} useful|what did .{1,50} help)\b|"
    r"\b(?:ne zaman|hangi (?:durum|koşul)|ne olursa)\b.{0,70}"
    r"\b(?:işe yara|faydalı|yararlı|işlevsel)|"
    r"\b(?:neye yara|ne işe yara|neyi sağla|ne sağlam|neye hizmet|hangi fayda|ne kazan)|"
    r"\b(?:açıklama|anlatım|anlatma|gerekçe)\w*\b.{0,55}"
    r"\b(?:ne bekli|ne istiyor|neyi önems|ne arıyor)|"
    r"\b(?:gerekçelen|mantı[kğ])\w*\b.{0,45}\b(?:iste|istiyor|aradı|bekl)"
)
FORMAT = re.compile(
    r"\b(?:format|layout|style|punctuation|paragraph|parenthes[ei]s|heading|font|bullet|quotation mark)\w*|"
    r"\b(?:biçim|format|üsl[uû]p|üsl[uû]b|noktalama|madde işaret|"
    r"yazım|tipografi|görünüm|paragraf|parantez|tırnak|virgül|başlık|"
    r"tablo|liste|sütun|satır|punto|yazı tipi|kalın yaz|italik|"
    r"(?:kısa|uzun) çizgi|(?:anlatım|yazı) dili)\w*"
)
ASK_FORMAT = re.compile(
    r"\b(?:what|which) (?:format|layout|style)|\bhow (?:should|did) .{0,30}(?:format|write|present)|"
    r"\b(?:nasıl (?:yaz|sun|düzenle|göster|biçimlendir)|"
    r"(?:hangi|nasıl bir) (?:biçim|format|görünüm|düzen|üsl[uû][pb]|"
    r"başlık|noktalama|ton|yapı)|(?:biçim|format|görünüm|üsl[uû][pb])\w* nasıl)"
)
DIRECT_CAUSE = re.compile(
    r"\b(?:because|so that|[ıi]n order to|my (?:aim|reason|goal|intention) (?:was|is)|"
    r"so [iı] (?:could|would)|for (?:this|that) reason)\b|"
    r"\b(?:çünkü|zira|böylece|böylelikle|bu sayede|bu yüzden|bu nedenle|bundan dolayı|"
    r"bu amaçla|bu sebeple|niyetim\w*|amac[ıi]m\w*|hedefim\w*|maksadım\w*|"
    r"sebebi\b|nedeni\b|gerekçem\w*|istiyorum ki)\b"
)
PURPOSE_CLAUSE = re.compile(
    r"\b\w+(?:mak|mek|ma[msnz]\w*|me[msnz]\w*|diği\w*|dığı\w*|"
    r"duğu\w*|düğü\w*|tığı\w*|tiği\w*|tuğu\w*|tüğü\w*) için\b|"
    r"\b\w+(?:sin|sın|sun|sün|eyim|ayım|elim|alım) diye\b|"
    r"\b\w+(?:abileyim|ebileyim)\b"
)
EXPLAIN = re.compile(r"\b(?:gerekçelen|mantı[kğ]|nedenini|gerekçesini)\w*")
REQUEST = re.compile(
    r"\b(?:want(?:ed)?|preferr?ed|prefer|add|remove|use|show|write|choose)\b|"
    r"\b(?:ist[ie]\w*|tercih\w*|kullan\w*|yaz|yazman\w*|sun\w*|göster\w*|"
    r"kaldır\w*|sil\w*|koy\w*|ekle\w*|çıkar\w*|ayır\w*|düzenle\w*|"
    r"çevir\w*|olsun|olmalı\w*|seç\w*|belirt\w*|böl\w*)\b"
)
EDIT = re.compile(
    r"\b(?:add|remove|use|show|write|choose|prefer|want|keep|omit)\b|"
    r"\b(?:kullan|yaz|sun|göster|kaldır|sil|koy|ekle|çıkar|ayır|"
    r"düzenle|çevir|belirt|böl|listele|sırala)(?:y?[ıiuü]n|ma[nl]\w*|me[nl]\w*)?\b|"
    r"\b(?:olsun|olmalı\w*|ist[ie]\w*|tercih\w*)\b"
)
UNKNOWN = re.compile(
    r"\b(?:don['’]t know|do not know|can['’]t remember|cannot remember|not sure) (?:why|what)|"
    r"\b(?:reason|motive|purpose) (?:is |was )?(?:unclear|unknown|unstated)|"
    r"\b(?:neden\w*|sebeb\w*|gerekçe\w*|ama[çc]\w*|biçim\w*|format\w*)"
    r"(?:\s+\w+){0,2}\s+(?:belirsiz|bilinm\w*|bilmiyor\w*|"
    r"hatırlamıyor\w*|belirtilme\w*|söyleme\w*|yok)\b"
)
OPEN_COMPARISON = re.compile(r"\b(?:which other|what other|where else|başka nerede|(?:başka|diğer) (?:hangi|bir|ne))\b")
FORMAT_PROPERTY = re.compile(r"\b(?:biçim|format|üsl[uû][pb]|noktalama|yazım|tipografi)\w*")
GENERIC_CUE = re.compile(
    r"(?:why|reason|purpose|motivation|rationale|choose|chose|chosen|choosing|choice|pick|picked|select|selected|prefer|preferred|made|decide|decided|decision)|"
    r"(?:ama[çc]|gerekçe|neden|sebe[bp]|mantı[kğ]|hedef|motivasyon|maksat|maksad|"
    r"biçim|format|üsl[uû][pb]|noktalama|nasıl|neydi|ist[ie]|yara|açıkla|anlat|"
    r"kullan|belirt|seç[mt]|bekl|tercih)\w*"
)


def intent(question):
    if WHY.search(question):
        return "reason"
    if ASK_FORMAT.search(question):
        return "format"
    if UTILITY.search(question):
        return "utility"
    if PURPOSE.search(question):
        return "reason"
    if FORMAT_PROPERTY.search(question) or (FORMAT.search(question) and REQUEST.search(question)):
        return "format"
    return None


def evidence(quote, mode):
    """Use the strongest supported clause, so length and repetition earn no bonus."""
    best = 0
    # A period surrounded by spaces can itself be the object of an edit.
    for clause in re.split(r"(?<=\S[.!?;])\s+|[\r\n]+", quote):
        clause = clause.strip()
        if UNKNOWN.search(clause):
            continue
        if mode == "format":
            properties = list(FORMAT.finditer(clause))
            edits = list(EDIT.finditer(clause))
            if properties and edits:
                # A named property followed by a nearby edit verb specifies
                # more than a bare request to list or present something.
                if any(prop.end() <= edit.start() and
                       len(clause[prop.end():edit.start()].split()) <= 5
                       for prop in properties for edit in edits):
                    return 3
                best = 2
        elif not clause.endswith("?"):
            if DIRECT_CAUSE.search(clause):
                return 3
            if PURPOSE_CLAUSE.search(clause):
                best = 2
            if mode == "utility" and EXPLAIN.search(clause) and REQUEST.search(clause):
                best = 2
    return best


def words(text):
    return {w for w in re.findall(r"[^\W_]+", text) if w not in STOP_WORDS}


def named_chats(question, labels):
    """Use title words, including simple Turkish suffixes, as topical anchors.

    When two titles share 'North' and only one also matches 'Harbor', the
    extra word disambiguates them. Independent named topics can both survive.
    """
    query_words = words(question)
    matches = {}
    for label in set(labels):
        hits = {w for w in words(folded(label)) if w in query_words or
                (len(w) >= 4 and any(q.startswith(w) for q in query_words))}
        if hits:
            matches[label] = hits
    return {label for label, hits in matches.items()
            if not any(hits < other for other in matches.values())}


def grounded_packet(rankings, mode, scope, open_comparison, quotes, labels, query_terms):
    if mode is None:
        return packet(rankings)
    eligible = []
    for key in packet(rankings, limit=None):
        label = labels[key]
        if scope and label not in scope and not open_comparison:
            continue
        quote = quotes[key]
        # Without a named episode, a linguistic marker alone cannot establish
        # which event the question refers to.
        overlap = query_terms.intersection(terms(quote))
        if label not in scope and not overlap:
            continue
        strength = evidence(quote, mode)
        if strength:
            eligible.append((key, strength))

    # The stable sort retains reciprocal-rank fusion within each evidence tier.
    eligible.sort(key=lambda item: -item[1])
    selected = []
    covered = set()
    for key, _ in eligible:
        label = labels[key]
        if label in scope and label not in covered:
            selected.append(key)
            covered.add(label)
    remaining = [key for key, _ in eligible if key not in selected]
    return (selected + remaining)[:4]


def generate_grounded_packets(source_rows, query_rows, wiki_rows, layer_rows):
    """Return original source IDs as {query_id: {A: raw, B: +wiki, C: +layer}}.

    Each packet contains at most four distinct sources. A scoped purpose or
    format question can yield an empty or partial C packet when evidence is absent.
    A and B are the unchanged lexical controls on chat + newline + user text.
    """
    source_rows = list(source_rows)
    sources = identified(source_rows, "sources.json")
    queries = identified(query_rows, "queries.json")
    labels = {row["id"]: row.get("chat", "") for row in source_rows}
    if any(not isinstance(label, str) for label in labels.values()):
        raise ValueError("sources.json: chat must be text")
    quotes = {key: folded(text) for key, text in sources.items()}
    documents = {
        "raw": [(labels[key] + "\n" + text, [key]) for key, text in sources.items()],
        "wiki": linked_documents(wiki_rows, sources, "wiki.json"),
        "layer": linked_documents(layer_rows, sources, "layer.json"),
    }
    result = {}
    with closing(sqlite3.connect(":memory:")) as db:
        for name, docs in documents.items():
            index(db, name, docs)
        for key, text in queries.items():
            question = folded(text)
            query_terms = set(terms(text))
            query = " OR ".join(f'"{term}"' for term in sorted(query_terms))
            rankings = [ranks(db, name, docs, query) for name, docs in documents.items()]
            mode = intent(question)
            scope = named_chats(question, labels.values()) if mode else set()
            open_comparison = bool(OPEN_COMPARISON.search(question))
            topical_terms = {term for word in words(question) if not GENERIC_CUE.fullmatch(word)
                             for term in terms(word)}
            result[key] = {
                "A": packet(rankings[:1]),
                "B": packet(rankings[:2]),
                "C": grounded_packet(rankings, mode, scope, open_comparison,
                                     quotes, labels, topical_terms),
            }
    return result
