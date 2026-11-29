# Using a chat client

Use a client that can read your local files and run Python. The command returns passages and references as JSON. Your chat client writes the answer. The Python program itself makes no model calls.

Add the following to the instructions your client reads for this vault. Replace `PROJECT` and `VAULT` with absolute paths. Try the [two sample decisions](../README.md#try-it) before enabling capture in a personal vault.

```text
When I ask about a past decision, read PROJECT/prompts/master-prompt.md.
Run python "PROJECT/memory.py" --vault "VAULT" recall "my actual question".
Quote the relevant passages and link to their sources. When comparing two
decisions, give evidence from each. Respect any request to turn memory off.
```

## Capturing a message

If the client has permission to save memories, it can capture decisions from ordinary conversation. It needs the original text, speaker, message and thread identifiers, and a timestamp with a time zone. If the client cannot verify those details, leave the message uncaptured. An existing note can also be cited using the [passage registry](obsidian.md).

Use [greenhouse.json](../examples/greenhouse.json) as the input shape. Keep the same `episode.id` when revisiting an event. Omit `interpretation` if the source gives too little evidence. To supply UTF-8 JSON on standard input, run:

```sh
python memory.py --vault "VAULT" capture --file -
```

Check the exit status and the returned `source_ref`. Vault files stay on the device unless a sync service moves them. A client that sends retrieved passages to a hosted model is subject to that client's settings.

New vaults put records in `notes/Experience Memory/`. In an existing Turkish vault, the CLI can follow the original folder names and message links. Instructions using `deneyim.py kaydet` or `sor` still work with the same `--vault` option. Ask in English or Turkish using wording that overlaps the saved passage. The local search does not translate a question into the language of the source.

## Asking what was known then

Append `--as-of 2026-05-01` to include records available by the end of that UTC day. For an exact instant, use an ISO 8601 timestamp with a time zone. A message imported today is absent from yesterday’s view even if it describes an older event. Current note passages without verified historical availability are omitted from dated queries.
