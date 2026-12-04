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
Measured: `make cost` (full run, 1 min 20 s), local Docker on the Windows host, raw data in
`results/02_cost.csv` and `results/02_cost_sizes.csv`. These files replace the first run's; that
run's raw data stays in git at commit 4eddb28.

| scheme | table | index | load |
|---|---|---|---|
| plaintext `text` | 552 kB | **112 kB** | 129 ms |
| plaintext `char(2)` | 552 kB | 280 kB | 127 ms |
| deterministic | 712 kB | **104 kB** | 133 ms |
| random | 864 kB | none | 140 ms |

| value (rank) | text / char(2) / DET / RND: server ms (one EXPLAIN) | warm e2e median ms | cold buffer reads |
|---|---|---|---|
| MA (#1, 27.5%) | 0.88 / 2.04 / 0.86 / 3.14 | 4.41 / 7.28 / 4.35 / 84.1 | 68 / 73 / 88 / 103 |
| FR (#2, 14.2%) | 0.62 / 0.76 / 1.09 / 2.27 | 4.11 / 4.25 / 4.48 / 87.3 | 67 / 69 / 87 / 103 |
| DE (#5, 5.5%) | 0.35 / 0.62 / 0.39 / 1.74 | 4.30 / 3.21 / 3.24 / 46.9 | 66 / 67 / 86 / 103 |
| PT (#10, 2.9%) | 0.24 / 0.42 / 0.42 / 3.26 | 3.35 / 3.48 / 4.03 / 82.9 | 66 / 66 / 83 / 103 |
| NG (#20, 1.5%) | 0.15 / 0.47 / 0.38 / 2.46 | 2.27 / 3.15 / 5.10 / 84.1 | 62 / 62 / 72 / 103 |

Plans: Bitmap Heap Scan > Bitmap Index Scan for text, char(2) and DET at every rank; Seq Scan
for RND. All 20 cold lookups returned exactly `matching_rows` ids (the new check).

Right or wrong, and why:
1. **Index size: right.** text 112 kB and char(2) 280 kB, as in the quick run; DET 104 kB,
   inside the predicted 100-130 kB (128 kB in the quick run with another key). DET / text =
   0.93, just under our "1.0-1.2×": with deduplication on both, the index size comes from the
   page splits (which depend on the key's ciphertext order), not from the 16-byte longer key.
   **Conclusion for the paper: a deterministic index costs about the same as a plaintext
   `text` index (0.9-1.1×).** The 2.7× gap of the first run was the `char(2)` type, not
   encryption.
2. **Table size: right.** text = char(2) = 552 kB.
3. **Plans: right.** Same plan for the three indexed schemes at every rank.
4. **Warm latency: wrong, two ways.**
   - *The host was 2-4× slower than in the first run* (2026-12-03): RND 47-87 ms instead of
     18-20 ms, the fastest lookup 2.3 ms instead of 0.9 ms, with medians moving by up to 3 ms
     between neighbouring rows (char(2) MA has a 42 ms max). The machine was running other
     background load; we did not control it. So end-to-end medians **cannot separate text,
     char(2) and DET on this run**, and our ±0.3 ms claim is not supported here. RND / DET is
     14-21× (first run: 9-16×), the same order of magnitude, but noisier.
   - *text is faster than char(2) on the server, at every rank:* 0.15-0.88 ms vs 0.42-2.04 ms.
     We predicted no difference. Without deduplication, the char(2) bitmap index scan walks one
     index tuple per row (2,747 at MA) instead of one posting list per value, and `bpchar`
     equality also strips trailing spaces on each comparison. Caveat: each server time is a
     single EXPLAIN ANALYZE, so this is a consistent direction, not a measured size of effect.
5. **Cold: right.** 0 failed row checks. text reads 0-5 fewer pages than char(2) (68 vs 73 at
   MA, equal at PT and NG), as predicted: same heap pages, fewer index pages.
6. **Run time: right** (1 min 20 s for the full run; CI uses `--quick`).

**Threats to validity (added to the paper's list):** end-to-end latency on a shared Windows
laptop varies 2-4× between days, so latency claims must come from runs made back to back in one
session, or from server time. For the TAG_b benchmark we will run all schemes in the same
session and report server time next to end-to-end time.
