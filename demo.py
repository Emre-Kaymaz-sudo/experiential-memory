"""Run a before/after comparison on a small fictional experience archive."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from src.bellek import coping, load_dataset, open_store, recall, related


EXAMPLE = Path(__file__).parent / "examples" / "rehearsal.json"
SNAPSHOT = "2026-11-20"
FOLLOW_UP = "2026-11-24"
GOALS = {
    "timing": ("Come in on time", ("signal", "timing")),
    "silence": ("Decide who should fill a silence", ("silence", "turn-taking")),
}
COPING_LABELS = {
    "available": "Saw a way to intervene",
    "unavailable": "Saw no way to intervene",
    "unknown": "No account from the speaker",
}
LEGACY_CUES = {"signal": "isaret", "timing": "zamanlama", "silence": "sessizlik", "turn-taking": "soz-sirasi"}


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
            detail = "Accounts from the same day disagree"
        elif row["state"] == "unknown" and row["evidence"]:
            detail = "The speaker was unsure"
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
                f"Matching cues: {row['hits']}" if cues else "No goal selected",
                row["source"],
                row["evidence"],
            ),
            "matches": row["matches"],
        }
        for row in rows
    ]


def comparison(db, *, legacy=False):
    topic_matches = related(db, "p1", as_of=SNAPSHOT)
    construct_matches = related(db, "p1", "sira-v1" if legacy else "turn-taking-v1", as_of=SNAPSHOT)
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
                    display_item(row, "Reported tension", row["affect_source"], row["affect_quote"])
                    for row in snapshot
                ],
                "after": assessment_items(snapshot),
                "later": assessment_items(coping(db, as_of=FOLLOW_UP)),
            },
            "conway": {
                "before": ranked_items(db, []),
                **{key: ranked_items(db, [LEGACY_CUES[c] for c in cues] if legacy else cues)
                   for key, (_, cues) in GOALS.items()},
            },
        }
    }


def print_comparison(result):
    headings = {
        "kelly": {"before": "Same topic", "after": "Same personal criterion"},
        "scherer": {
            "before": "Who reported tension",
            "after": "Options reported by November 20",
            "later": "Options reported by November 24",
        },
        "conway": {"before": "Without a retrieval goal", **{k: v[0] for k, v in GOALS.items()}},
    }
    print("Rehearsals and a conference talk (fictional records)")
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
                    print(f"      Goal · {item['goal']} ({item['goal_source']})")
                for dimension, alternatives in item.get("conflicts", {}).items():
                    field = "Goal" if dimension == "goal" else "Option"
                    for alternative in alternatives:
                        print(f"      {field} · “{alternative['quote']}” ({alternative['source']})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the comparison as JSON")
    parser.add_argument("--db", type=Path, help="Keep the sample records in this SQLite file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with closing(open_store(args.db or ":memory:")) as db:
        # Retain the original quotations when reopening a previously saved Turkish demo.
        legacy = db.execute("SELECT 1 FROM constructs WHERE id='sira-v1' AND source_statement='p-olcut'").fetchone()
        if not legacy:
            load_dataset(db, json.loads(EXAMPLE.read_text(encoding="utf-8")))
        result = comparison(db, legacy=bool(legacy))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_comparison(result)


if __name__ == "__main__":
    main()
