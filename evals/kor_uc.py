"""Üç dizini aynı kaynaklar üzerinde sınayan yerel erişim deneyi.

python -m evals.kor_uc prepare ÖZEL_DİZİN --prompt MASTER_PROMPT
python -m evals.kor_uc blind ÖZEL_DİZİN
python -m evals.kor_uc score ÖZEL_DİZİN

input.json: sources [{id,chat,sent_at,text}], holdouts [{id,chat,sent_at}],
wiki/criteria/jung [{text,sources:[id,...]}], queries [{id,text,control:bool}].
İndeksler sorulara ve saklı mesajlara bakılmadan erken alıntılardan hazırlanır.
Daha sonra aynı cevaplayıcıya yalnız packets.json verilir. answers.json paket
kimliğini cevap metnine, votes.json kişisel soru kimliğini seçilen A/B/C
harflerinin listesine eşler. Boş liste bütün cevapların reddidir. İsteğe
bağlı control-checks.json kontrol sorusunu doğru kabul edilen harflere eşler.
"""

import argparse
import hashlib
import json
import secrets
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from itertools import combinations
from pathlib import Path

from src.metin_erisim import identified, index, linked_documents, packet, ranks, terms


ARMS = ("wiki", "criteria", "jung")
LETTERS = "ABC"
TOP_K = 4
SOURCE_CHARS = 1200
ANSWER_WORDS = 85


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def publish(path, data):
    """Install only complete files and preserve frozen artifacts on rerun."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(data)
    try:
        try:
            path.hardlink_to(temp)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError(f"{path.name} sabitlendi; yeni koşu için başka dizin kullan")
    finally:
        temp.unlink(missing_ok=True)


def dated(row):
    value = datetime.fromisoformat(row["sent_at"])
    if not value.tzinfo or not isinstance(row["chat"], str) or not row["chat"].strip():
        raise ValueError("Kaynakta saat dilimli sent_at ve chat olmalı")
    return value


def validate(data):
    for name in ("sources", "holdouts", "wiki", "criteria", "jung", "queries"):
        if not isinstance(data.get(name), list):
            raise ValueError(f"{name} liste olmalı")
    sources = identified(data["sources"], "sources")
    queries = identified(data["queries"], "queries")
    if not sources or not queries or not data["holdouts"]:
        raise ValueError("En az bir kaynak, saklı mesaj ve soru gerekli")
    cutoffs = {}
    used_ids = set(sources)
    for row in data["holdouts"]:
        when = dated(row)
        if not isinstance(row["id"], str) or not row["id"].strip() or row["id"] in used_ids:
            raise ValueError("Saklı mesaj kimliği boş, yinelenmiş veya erişim havuzunda")
        used_ids.add(row["id"])
        chat = row["chat"]
        cutoffs[chat] = min(when, cutoffs.get(chat, when))
    chats = set()
    for row in data["sources"]:
        when = dated(row)
        chats.add(row["chat"])
        if not row["text"].strip():
            raise ValueError("Kaynak metni boş")
        if row["chat"] in cutoffs and when >= cutoffs[row["chat"]]:
            raise ValueError("Saklı mesaj veya daha geç tarihli kaynak erişim havuzunda")
    if cutoffs.keys() - chats:
        raise ValueError("Saklı mesaj için erken sohbet bölümü yok")
    if any(not isinstance(q.get("control", False), bool) or not q["text"].strip()
           for q in data["queries"]):
        raise ValueError("Geçersiz soru veya kontrol işareti")
    if not any(q.get("control") for q in data["queries"]):
        raise ValueError("En az bir negatif kontrol sorusu gerekli")
    return sources, queries


def retrieve(data):
    sources, queries = validate(data)
    streams = {"raw": [(text, [key]) for key, text in sources.items()]}
    for arm in ARMS:
        streams[arm] = linked_documents(data[arm], sources, arm)
    selected = {}
    with closing(sqlite3.connect(":memory:")) as db:
        for name, docs in streams.items():
            index(db, name, docs)
        for qid, question in queries.items():
            query = " OR ".join(f'"{term}"' for term in sorted(set(terms(question))))
            ordered = [ranks(db, name, docs, query) for name, docs in streams.items()]
            selected[qid] = {
                arm: sorted(packet(ordered[:n], TOP_K)) for n, arm in enumerate(ARMS, 2)
            }
    return selected


def prepare(directory, prompt_path):
    """Only the first prepare draws randomness. Interrupted publication can resume."""
    data = read(directory / "input.json")
    prompt = prompt_path.read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise ValueError("Ortak master prompt boş")
    selected = retrieve(data)
    sources = {row["id"]: row for row in data["sources"]}
    lock_path = directory / "key.private.json"
    choices, packets = {}, []
    rng = secrets.SystemRandom()
    if lock_path.exists():
        lock = read(lock_path)
    else:
        for q in data["queries"]:
            labels = rng.sample(ARMS, len(ARMS))
            ids = {}
            choices[q["id"]] = {}
            for label, arm in zip(LETTERS, labels):
                refs = tuple(selected[q["id"]][arm])
                if refs not in ids:
                    pid = secrets.token_hex(8)
                    ids[refs] = pid
                    quotes = []
                    for ref in refs:
                        row = sources[ref]
                        quote = row["text"][:SOURCE_CHARS]
                        quotes.append({"id": ref, "sent_at": row["sent_at"], "text": quote,
                                       "truncated": len(row["text"]) > len(quote)})
                    packets.append({"id": pid, "question": q["text"], "sources": quotes})
                choices[q["id"]][label] = {"arm": arm, "packet": ids[refs]}
        rng.shuffle(packets)
        lock = {"input_sha256": sha(encoded(data)), "prompt_sha256": sha(prompt.encode()),
                "salt": secrets.token_hex(32), "assignments": choices, "packets": packets}
        publish(lock_path, encoded(lock))
    if sha(encoded(data)) != lock["input_sha256"] or sha(prompt.encode()) != lock["prompt_sha256"]:
        raise ValueError("Girdi veya master prompt önkayıttan sonra değişti")
    publish(directory / "packets.json", encoded({
        "prompt": prompt, "answer_word_limit": ANSWER_WORDS, "source_limit": TOP_K,
        "source_char_limit": SOURCE_CHARS, "packets": lock["packets"],
    }))
    publish(directory / "key.sha256", (sha(lock_path.read_bytes()) + "\n").encode())


def frozen(directory):
    lock_path = directory / "key.private.json"
    if sha(lock_path.read_bytes()) != (directory / "key.sha256").read_text().strip():
        raise ValueError("Anahtar taahhüdü uyuşmuyor")
    lock = read(lock_path)
    data = read(directory / "input.json")
    if lock["input_sha256"] != sha(encoded(data)):
        raise ValueError("Sorular veya erken kaynaklar önkayıttan sonra değişti")
    sheet = read(directory / "packets.json")
    if (sheet["packets"] != lock["packets"] or sha(sheet["prompt"].encode()) != lock["prompt_sha256"]
            or (sheet["answer_word_limit"], sheet["source_limit"], sheet["source_char_limit"])
            != (ANSWER_WORDS, TOP_K, SOURCE_CHARS)):
        raise ValueError("Yanıtlayıcının paketi önkayıtla uyuşmuyor")
    return data, lock


def card_bytes(data, lock, answers):
    if set(answers) != {p["id"] for p in lock["packets"]}:
        raise ValueError("Her benzersiz paketin bir cevabı gerekli")
    if any(not isinstance(v, str) or not 1 <= len(v.split()) <= ANSWER_WORDS for v in answers.values()):
        raise ValueError(f"Her cevap 1 ile {ANSWER_WORDS} sözcük arasında olmalı")
    lines = ["# Kör cevap kartları", ""]
    for q in data["queries"]:
        lines.extend([f"## {q['id']}. {q['text']}", ""])
        for label in LETTERS:
            pid = lock["assignments"][q["id"]][label]["packet"]
            lines.extend([f"**{label}.** {answers[pid].strip()}", ""])
        if q.get("control"):
            lines.extend(["Kaynak kontrolü. Kişisel uyum oyu gerekmiyor.", ""])
    return "\n".join(lines).encode()


def blind(directory):
    data, lock = frozen(directory)
    cards = card_bytes(data, lock, read(directory / "answers.json"))
    publish(directory / "Kor-kartlar.md", cards)
    publish(directory / "cards.sha256", (sha(cards) + "\n").encode())


def selections(path, qids):
    choices = read(path)
    if not isinstance(choices, dict) or set(choices) != set(qids):
        raise ValueError(f"{path.name}: soru kimlikleri eksik veya fazla")
    for labels in choices.values():
        if (not isinstance(labels, list) or any(v not in list(LETTERS) for v in labels)
                or len(labels) != len(set(labels))):
            raise ValueError(f"{path.name}: her oy farklı A/B/C değerlerinden oluşmalı")
    return choices


def equivalent_choices(votes, assignments, answers):
    """Count every label with the exact answer displayed on a chosen card."""
    expanded = {}
    for qid, labels in votes.items():
        texts = {label: answers[item["packet"]].strip() for label, item in assignments[qid].items()}
        accepted = {texts[label] for label in labels}
        expanded[qid] = [label for label in LETTERS if texts[label] in accepted]
    return expanded


def score(directory):
    data, lock = frozen(directory)
    answers = read(directory / "answers.json")
    cards = card_bytes(data, lock, answers)
    if (cards != (directory / "Kor-kartlar.md").read_bytes()
            or sha(cards) != (directory / "cards.sha256").read_text().strip()):
        raise ValueError("Oylanan kartlar uyuşmuyor")
    votes = selections(directory / "votes.json", [q["id"] for q in data["queries"] if not q.get("control")])
    counted = equivalent_choices(votes, lock["assignments"], answers)
    pairwise = {}
    for left, right in combinations(ARMS, 2):
        counts = {left: 0, right: 0, "both_selected": 0, "both_unranked": 0, "all_rejected": 0}
        for qid, labels in counted.items():
            chosen = {lock["assignments"][qid][label]["arm"] for label in labels}
            in_pair = chosen.intersection((left, right))
            if len(in_pair) == 1:
                outcome = next(iter(in_pair))
            elif in_pair:
                outcome = "both_selected"
            else:
                outcome = "both_unranked" if chosen else "all_rejected"
            counts[outcome] += 1
        pairwise[f"{left}/{right}"] = counts
    control_ids = [q["id"] for q in data["queries"] if q.get("control")]
    check_path = directory / "control-checks.json"
    controls = {qid: None for qid in control_ids}
    raw_checks = None
    if check_path.exists():
        raw_checks = selections(check_path, control_ids)
        for qid, labels in equivalent_choices(raw_checks, lock["assignments"], answers).items():
            controls[qid] = {row["arm"]: label in labels for label, row in lock["assignments"][qid].items()}
    report = {"pairwise": pairwise, "controls": controls, "votes": votes,
              "counted_votes": counted, "control_checks": raw_checks,
              "assignments": lock["assignments"], "cards_sha256": sha(cards),
              "key_sha256": (directory / "key.sha256").read_text().strip()}
    output = directory / "Sonuc.json"
    if output.exists():
        previous = read(output)
        if "counted_votes" not in previous:
            # Keep the original published scoring intact when recounting an older run.
            for name in ("key_sha256", "cards_sha256", "votes"):
                if previous.get(name) != report[name]:
                    raise ValueError("Önceki sonuç başka anahtar, kart veya oylara ait")
            output = directory / "Sonuc-esdeger.json"
    publish(output, encoded(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "blind", "score"):
        cmd = sub.add_parser(action)
        cmd.add_argument("directory", type=Path)
        if action == "prepare":
            cmd.add_argument("--prompt", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.directory, args.prompt)
    elif args.action == "blind":
        blind(args.directory)
    else:
        score(args.directory)


if __name__ == "__main__":
    main()
