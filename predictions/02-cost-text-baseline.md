# 02: Cost of an equality lookup, with a `text` plaintext baseline
Date / author: 2026-12-04, Youssef Aouzah (builder & evaluator); reasoning drafted with an LLM assistant, logged for the annex
Experiment script: experiments/02_cost.py (`make cost`)
Parameters: same as predictions/02-cost.md (Zipf s=1, K=20, seed 42, 10,000 rows; ranks 1, 2,
5, 10, 20; 30 warm repetitions, median; cold = one lookup after `docker compose restart
postgres`), with four tables: `t11.cost_plain_text` (new baseline), `t11.cost_plain_char2` (the
old baseline), `t11.cost_det`, `t11.cost_rnd`. Fresh key per run, as before.

Why: in the first run the plaintext index (`char(2)`) was 2.7× bigger than the DET one, because
B-tree deduplication is off for `bpchar`. Malek's review of #4 asked for a `text` baseline and a
row-count check on cold lookups (#8).

**Honesty note.** Before writing this, I ran `--quick` (3 reps, ranks 1 and 20) once to check
that the code works. It printed sizes: text 112 kB, char(2) 280 kB, DET 128 kB, RND no index. So
the size numbers below are **not blind**. The plan and latency predictions are about the full run
(30 reps, 5 ranks), but the quick run also showed bitmap plans for text at both ranks.

## Prediction (committed before the run)
We expect:

1. **Index size.**
   - text ≈ 112 kB, char(2) ≈ 280 kB, as in the quick run. Both are key-independent, so the
     result should be identical every run.
   - The 88 kB I measured by hand in the first run came from `CREATE INDEX` *after* the data
     was loaded (a sorted bulk build that packs pages full). The runner creates the index
     *before* `COPY`, so pages split as rows arrive and end up partly empty. That explains the
     gap; it is not a type effect.
   - **DET varies with the key: between about 100 and 130 kB** (104 kB in the first run, 128 kB
     in the quick run). The data is the same, but a fresh key changes the sort order of the 20
     ciphertexts, so the inserts split different pages.
   - So the fair comparison is **DET ≈ 1.0-1.2× text**, not 0.4× as the char(2) baseline made
     it look.
2. **Table size:** text = char(2) (about 552 kB). For 2-letter values, both are stored as a
   3-byte varlena: char(2) pads only to 2 characters, so there is nothing to pad.
3. **Plans:** text = char(2) = DET for every value, **Bitmap Heap Scan at every rank**, for the
   CPU-cost reason found in the first run (159.9 vs 189.0). RND stays a Seq Scan.
4. **Warm end-to-end latency:** text ≈ char(2) ≈ DET within about ±0.3 ms at each rank. text is
   **not** faster than char(2): the query touches the same heap pages, and a 280 vs 112 kB index
   is only a few extra pages in shared buffers. RND about 9-16× DET, as before.
5. **Cold:**
   - The new check passes: every cold lookup returns exactly `matching_rows` ids.
   - text reads a few fewer pages than char(2) (smaller index: about 2-5 pages fewer). The heap
     pages are the same.
6. **CI quick mode:** runs in under a minute; the full run takes about 1 minute (4 schemes × 5
   values × 2 restarts).

Numeric guess: index kB text / char(2) / DET = 112 / 280 / 100-130; warm e2e rank 1 text /
char(2) / DET ≈ 2 / 2 / 2 ms, rank 20 ≈ 1 / 1 / 1 ms (Windows host floor); plans Bitmap
everywhere except RND; 0 failed row checks.

## Result (added after the run, separate commit)
Measured:
Right or wrong, and why:
