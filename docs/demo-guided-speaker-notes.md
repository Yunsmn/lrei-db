# Guided demo: speaker notes

Run `make up`, then `uv run python -m t11.demo_guided --pause` from the repository root. The terminal shows commands and live outputs only. Press Enter to move to the next numbered step. A fresh key is generated on every run, so ciphertexts, tag assignments, group sizes, and some counts will vary. This is one illustrative run, not the recorded averages in `results/`.

## Before step 1: setup

**Say:** “The Python client creates 10,000 synthetic customer rows with a skewed distribution over 20 country codes. It generates a fresh symmetric key and encrypts the country field before sending rows to PostgreSQL. The server stores ciphertext and tags; it does not receive the key. `ANALYZE` creates planner statistics. We use separate demo tables, so this run does not replace the recorded experiment results.”

**Understand:** `COPY` loads the encrypted rows. DET stores the same ciphertext for equal values. TAG uses fresh ciphertext for each encryption and puts a short, deterministic group label beside it. The displayed sample encryptions are client-side examples made with the same key, not rows read back from PostgreSQL.

## 1. Stored values and a DET lookup

**Say:** “Here MA appears twice. Under DET, both encryptions are identical. Under TAG, their ciphertexts differ, while their two-bit tags match. For a DET lookup, the client encrypts MA and sends the resulting bytes as the SQL parameter. PostgreSQL compares bytes and returns matching row IDs without knowing MA or the key.”

**Understand:** The server sees the repeated DET ciphertext and can group equal plaintexts even though it cannot decrypt them. With TAG, the server sees a group shared by multiple countries. TAG still leaks equality at the group level. The number of matching IDs is the number of MA rows in this synthetic sample.

## 2. Planner statistics

**Say:** “An observer with access to `pg_stats` asks PostgreSQL for the statistics on the encrypted column and the tag column. The output includes distinct-value estimates and frequent-value proportions. PostgreSQL computed these for query planning after `ANALYZE`; the observer has not decrypted the data.”

**Understand:** DET has repeated ciphertexts, so its frequency pattern reflects the country frequency pattern. TAG combines several countries in each group, so the visible frequencies are group totals. Statistics are an observation channel; the exact privileges available to a real attacker depend on the database setup.

## 3. Frequency attack

**Say:** “The attacker combines the observed DET frequencies with an assumed public country distribution and matches values by frequency rank. The first output shows three guesses. The recovery table is scored by our evaluator using the synthetic truth, which the attacker does not have.”

**Understand:** The top-country baseline means always guessing the most common country. DET can leak substantial information when the distribution is distinctive. TAG reduces precision because several countries share each tag. These percentages are from this run with one key; use the experiment results when reporting measured performance.

## 4. TAG lookup

**Say:** “The client computes the tag for MA and sends it to PostgreSQL. PostgreSQL returns every row in that tag group. The client decrypts those candidates and discards other countries. The output shows the query plan, candidate count, false positives, and the final MA count.”

**Understand:** The database does not decide which candidate plaintext equals MA. The client does. The plan may show a sequential scan or an index scan: the planner chooses based on estimated cost, so do not call it an index scan unless the displayed plan says so. A shorter tag usually means more false positives and more client work.

## 5. Known inserts, padding, and rewrite

**Say:** “First we pad all four two-bit groups with encrypted decoys until their row counts match. Then we insert two known values into both plain TAG and padded TAG tables. The attacker compares group counts before and after, and uses `xmin` to see which groups got new row versions. With plain TAG, one group changes and identifies the inserted value’s group. With padding, either every group grows by one, or a decoy is replaced. In the replacement case, the client also rewrites one row in every other group, so `xmin` shows writes in all groups. The final MA lookup verifies that real search results are still correct.”

**Understand:** The script picks the second value to exercise the other padding path under the fresh key; its value may change between runs. `xmin` is PostgreSQL row-version metadata. The counts and writes shown here do not identify the inserted country’s group in the padded table. This does not prove the whole scheme hides every form of leakage. Search patterns, repeated probes, and whether decoys look realistic in other columns are separate limits.

## Questions likely to come up

- **Who holds the key?** The Python client. This demo uses symmetric keys; there is no public/private key pair. PostgreSQL receives encrypted values and tag parameters.
- **Why does a two-bit tag have four groups?** Two bits encode `00`, `01`, `10`, and `11`.
- **Why do the counts change between runs?** The synthetic sample is fixed by seed, but each run generates a fresh key, changing which countries share tags. The code may choose a different second insert value to show both paths.
- **What does the attacker control?** In step 3, the assumed distribution and the statistics they can read. In step 5, a known inserted value and the before/after observations. The demo does not grant them the client key.
- **What do the recovery numbers mean?** The percentage of synthetic rows for which the evaluator finds the attacker’s guessed country correct. They are a single-run demonstration, not a performance or security guarantee.
