# Recovering receipts after a file sync

A receipt is a Markdown record of completed work. It contains an event ID, timestamp, summary and links to the files that support it. A file sync can copy a receipt from one device while the other device still has an older database or a different copy of the index.

After the files arrive, run this command on each device:

```sh
python memory.py --vault "path/to/vault" sync --state "path/to/local-state"
```

Choose a separate state directory outside the synced vault for each device and vault. The command scans `receipts/`, imports missing events into `receipt-sync.sqlite3`, and updates the daily page in `daily/v3/` and the aggregate page at `knowledge/v3/outcomes.md`. It expects the managed receipt format written by the V3 vault tools. Ordinary notes are left alone. The command runs once per invocation.

## What gets merged

Suppose a laptop records a release while a second device records a field trial. Both started with the same baseline. The second device sends its receipt and its two-row index to the laptop. Once the supporting files are present, sync imports the field trial, keeps the release, and lists all three events in both indexes. A repeat run imports zero events.

If two source files claim the same ID with different contents, or an index contains a handwritten annotation, the command preserves the disputed file and reports its path in `conflicts`. Other valid receipts can still be imported. A missing reference can be resolved by syncing the referenced note and running the command again. Check the exit status before treating a sync as complete.

A legacy index has no record of who edited it. A page that exactly matches a generated subset containing a newly arrived receipt is eligible for merging. A hand edit that produces exactly those bytes cannot be distinguished from another device's generated page. Keep free-form notes in a separate file and link them from the receipt.

The [two-writer regression test](../tests/test_receipt_sync.py) runs this sequence with two temporary vaults, including a byte-for-byte check on a repeat run:

```sh
python -m unittest discover -s tests -p test_receipt_sync.py -v
```
