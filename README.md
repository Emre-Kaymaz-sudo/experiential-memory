# Experience Memory

A local tool for answering questions about past decisions from chat messages and Obsidian notes. It keeps the speaker’s words, the event they describe, and later interpretations in separate Markdown records. You can follow a comparison all the way back to the sentence on each side.

## Try it

You need Python 3.12 or later with SQLite FTS5. From a clone of this repository, run:

```sh
mkdir example-vault
python memory.py --vault example-vault capture --file examples/greenhouse.json
python memory.py --vault example-vault capture --file examples/map.json
python memory.py --vault example-vault recall "Which other experience shares the same criterion as the greenhouse label?"
```

The first match in `related_experiences` pairs **Choosing a greenhouse label** with **Packing a trail map**. Its evidence comes from two fictional messages:

> “I chose the pencil label because I could still read the plant name after watering.”
>
> “I packed the waterproof map because I needed to read the route back in the rain.”

Both input files carry the proposed criterion *legible when wet*. The query retrieves that shared annotation and its supporting passages. The result is marked `hypothesis` so a reader can disagree with the connection. If you want to know whether those annotations actually improve recall on your own conversations, the [blind comparison](docs/blind-test.md) tests plain retrieval, retrieval with decision criteria, and retrieval with the Jung rings added.

## In a chat

A chat client with local file access can run `capture` and `recall` during a conversation. The CLI returns JSON with quotations, dates and links, and the client writes the answer. Append `--as-of` to ask what the vault could have shown on a particular date. The CLI works offline. [Chat setup](docs/chat.md) · [Instructions for the answering agent](prompts/master-prompt.md)

## In Obsidian

The optional plugin arranges interpretations by ring. Select an experience to inspect the message or note passage behind it. A ring represents a reading of that passage. There is no personality score. [Plugin setup and note format](docs/obsidian.md)

![Obsidian ring view with fictional experiences and their sources](docs/graph-preview.png)

## After a file sync

When two devices record work independently, one can receive a Markdown receipt before its local database knows about it. Run `python memory.py --vault VAULT sync --state STATE` on that device. It imports missing receipts, reconciles the daily and aggregate indexes, and reports handwritten changes for review. [Two-device example](docs/sync.md)

## Development

```sh
python -m unittest discover -s tests -v
node --test tests/graph.test.cjs
```

For a separate worked example, `python demo.py` compares two rehearsals and a conference talk. The first rehearsal matches the second by topic, but it matches the talk when the speaker asks, “How did I know it was my turn?” The demo also shows how a later recollection changes what the archive can say about the speaker’s options. [Fictional records](examples/rehearsal.json)
