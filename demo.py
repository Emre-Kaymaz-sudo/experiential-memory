"""Run a before/after comparison on a small fictional experience archive."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from src.bellek import coping, load_dataset, open_store, recall, related


EXAMPLE = Path(__file__).parent / "examples" / "prova.json"
SNAPSHOT = "2026-11-20"
FOLLOW_UP = "2026-11-24"
GOALS = {
    "timing": ("Doğru anda girmek", ("isaret", "zamanlama")),
    "silence": ("Sessizliği doldurma sorumluluğu", ("sessizlik", "soz-sirasi")),
}
COPING_LABELS = {
    "available": "Müdahale seçeneği gördüm",
    "unavailable": "Müdahale seçeneği görmedim",
    "unknown": "Kullanıcı beyanı yok",
}


def display_item(row, detail, source=None, quote=None):
    return {
        "id": row["episode_id"],
        "title": row["title"],
        "detail": detail,
        "source": source,
        "quote": quote,
    }


def assessment_items(rows):
    items = []
    for row in rows:
        detail = COPING_LABELS[row["state"]]
        if "coping" in row["conflicts"]:
            detail = "Aynı güne ait yanıtlar çelişiyor"
        elif row["state"] == "unknown" and row["evidence"]:
            detail = "Kullanıcı belirsizlik bildirdi"
        item = {
            **display_item(row, detail, row["source"], row["evidence"]),
            "goal": row["goal"],
            "goal_source": row["goal_source"],
        }
        if row["conflicts"]:
            item["conflicts"] = row["conflicts"]
        items.append(item)
    return items


def ranked_items(db, cues):
    rows = recall(db, cues, as_of=SNAPSHOT)
    return [
        {
            **display_item(
                row,
                f"{row['hits']} amaç ipucu eşleşti" if cues else "Amaç seçilmedi",
                row["source"],
                row["evidence"],
            ),
            "matches": row["matches"],
        }
        for row in rows
    ]


def comparison(db):
    topic_matches = related(db, "p1", as_of=SNAPSHOT)
    construct_matches = related(db, "p1", "sira-v1", as_of=SNAPSHOT)
    snapshot = coping(db, as_of=SNAPSHOT)
    return {
        "cases": {
            "kelly": {
                "before": [display_item(row, row["reason"]) for row in topic_matches],
                "after": [
                    display_item(row, row["reason"], row["source"], row["quote"])
                    for row in construct_matches
                ],
            },
            "scherer": {
                "before": [
                    display_item(row, "Gerilim bildirildi", row["affect_source"], row["affect_quote"])
                    for row in snapshot
                ],
                "after": assessment_items(snapshot),
                "later": assessment_items(coping(db, as_of=FOLLOW_UP)),
            },
            "conway": {
                "before": ranked_items(db, []),
                **{key: ranked_items(db, cues) for key, (_, cues) in GOALS.items()},
            },
        }
    }


def print_comparison(result):
    headings = {
        "kelly": {"before": "Aynı konu", "after": "Aynı kişisel ölçüt"},
        "scherer": {
            "before": "Gerilim bildirenler",
            "after": "20 Kasım'a kadar bildirilen seçenekler",
            "later": "24 Kasım'a kadar bildirilen seçenekler",
        },
        "conway": {"before": "Amaçsız liste", **{k: v[0] for k, v in GOALS.items()}},
    }
    print("Kurgusal arşiv · İlk prova / Duygulanım")
    for model, views in result["cases"].items():
        print(f"\n{model.capitalize()}")
        for key, items in views.items():
            print(f"  {headings[model][key]}")
            for item in items:
                print(f"    {item['title']} — {item['detail']}")
                if item.get("matches"):
                    for match in item["matches"]:
                        print(f"      {match['cue']} · “{match['quote']}” ({match['source']})")
                elif item["quote"]:
                    print(f"      “{item['quote']}” ({item['source']})")
                if item.get("goal"):
                    print(f"      Amaç · {item['goal']} ({item['goal_source']})")
                for dimension, alternatives in item.get("conflicts", {}).items():
                    field = "Amaç" if dimension == "goal" else "Müdahale seçeneği"
                    for alternative in alternatives:
                        print(f"      {field} · “{alternative['quote']}” ({alternative['source']})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Karşılaştırmayı JSON olarak yaz")
    parser.add_argument("--db", type=Path, help="Kurgusal örneği belirtilen SQLite dosyasında sakla")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with closing(open_store(args.db or ":memory:")) as db:
        load_dataset(db, json.loads(EXAMPLE.read_text(encoding="utf-8")))
        result = comparison(db)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_comparison(result)


if __name__ == "__main__":
    main()
