# Three-arm blind retrieval trial

This trial compares the passages each index brings back for the same question about a past decision. All three arms use the same source pool, answerer, prompt, and answer length.

| Arm | Indexes used to find passages |
| --- | --- |
| Wiki | Original messages and short, source-linked event summaries |
| Criteria | Wiki plus notes linking choices to the person's stated reasons |
| Jung | Criteria plus source-linked interpretations of what the person noticed or emphasized |

SQLite FTS5 ranks matches within each index. The runner combines rankings and selects up to four original passages per arm. The answerer sees the passages and the question. Identical passage sets for the same question share one answer. A participant's vote measures how well an answer fits their recollection. Historical accuracy requires independent evidence.

## Run the example

The [example input](../examples/blind/input.json) contains fictional radio, printmaking, workshop, and hiking conversations. From the project root, copy it to a fresh directory outside the repository and freeze the questions, source packets, and randomized A/B/C assignments.

```shell
python -c "import shutil; shutil.copytree('examples/blind', '../blind-trial')"
python -m evals.blind prepare ../blind-trial --prompt prompts/master-prompt.md
```

1. Give the answerer only `packets.json`. Ask them to follow its shared prompt, cite passage IDs, and answer each question using only the sources in that packet. Each answer may use up to 85 words. When the sources omit a reason, the answer can say so.
2. Save one answer per packet in `answers.json` in the run directory. Replace the placeholder ID below with an actual ID from `packets.json`.
3. Generate the cards. Keep `key.private.json` private until scoring. You can record `key.sha256` and `cards.sha256` separately before voting to verify the original files later.

```json
{"packet-id": "A short answer citing the supplied passages."}
```

```shell
python -m evals.blind blind ../blind-trial
```

4. Show the participant `cards.md`. Each question has its own randomized A/B/C order. Record the labels that fit each personal question in `votes.json`. Multiple selections are valid. An empty list rejects all three answers. The example's third question is a source check, so it has no entry in this file.
5. Optionally, have a reviewer who has not seen the key mark answers that handle the source check correctly. For example, `control-checks.json` can contain `{"3": ["A", "C"]}`. Skipping that file leaves the control unscored.

```json
{"1": ["A", "B"], "2": []}
```

```shell
python -m evals.blind score ../blind-trial
```

Read `results.json` for the three pairwise comparisons, control checks, assignments, and votes. Selecting one copy of an identical answer credits all labels that displayed it. For each pair, `both_selected` means both answers were accepted, `both_unranked` means only the third arm was accepted, and `all_rejected` means none were accepted.

## Use your own conversations

- Give every source a unique `id`, a `chat`, a time-zone-aware `sent_at`, and its original `text`. A later message used as a holdout only needs its ID, chat, and timestamp. The runner rejects any source at or after its chat's first holdout.
- Build the `wiki`, `criteria`, and `jung` indexes from the early messages before writing evaluation questions. Each index entry has `text` and a list of supporting source IDs. Use an empty index if the early messages offer no evidence for that layer.
- Write personal-fit questions and at least one negative control with `"control": true` whose answer is missing from the sources. The person preparing the input must check for information from later chats in derived notes or summaries.
- Collect personal-fit votes from the participant. The tool runs locally and makes no model calls. Interpretation costs, clinical validity, and performance for other people require separate evaluation.

## Continue an existing trial

Either module name, `evals.blind` or `evals.kor_uc`, can resume an existing run. An older assignment key keeps its original card text, filenames (`Kor-kartlar.md`, `Sonuc.json`), and hashes. Recounting an older report that predates credit for identical answers produces `Sonuc-esdeger.json` beside the original.
