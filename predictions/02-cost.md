# 02: Cost of an equality lookup: plaintext vs. deterministic vs. random
Date / author: 2026-12-03, Youssef Aouzah (builder & evaluator); reasoning drafted with an LLM (Claude), logged for the annex
Experiment script: experiments/02_cost.py (`make cost`)
Parameters: Zipf s=1, K=20, seed 42 on the 10,000 customer ids (same data as experiment 01); lookups for the countries of rank 1, 2, 5, 10, 20 (selectivity about 28% down to 1.4%); 30 warm repetitions (median); cold = first query after `docker compose restart postgres`; tables `t11.cost_plain` (B-tree on country), `t11.cost_det` (B-tree on country_ct), `t11.cost_rnd` (no index, client decrypts every row).

## Prediction (committed before the run)
We expect:

1. **Index size: DET ≈ plaintext (within 20%), about 100 kB each.** PostgreSQL 16's B-tree
   deduplication stores each distinct key once with a posting list of row pointers. With only 20
   distinct keys, the index is mostly about 10,000 row pointers (6 bytes each), so a 16-byte-longer
   key barely matters. RND gets no index (0 kB): it would be useless.
   **Table size:** plaintext about 570 kB < DET about 680 kB < RND about 830 kB (ciphertext of
   3 → 19 → 31 bytes per row).
2. **Plans: DET picks exactly the same plan as plaintext, for every value.** The planner sees
   the same exact histogram in `pg_stats` for both (experiment 01), so it estimates the same
   selectivity. Concretely: **Seq Scan for the common countries** (rank 1-5, 28%-6%: the table is
   only about 70 pages, and the matching rows are spread over nearly all of them) and **Bitmap
   Heap Scan with the index for the rare ones** (rank 20, 1.4%, maybe rank 10). So on this small
   table the index only helps for rare values, for plaintext and DET alike.
3. **Warm end-to-end latency:** plaintext ≈ DET (the token E(v) is one AES-SIV call, about
   10 µs): about 0.3-0.6 ms for rank 20, about 1.5-3 ms for rank 1 (2,750 ids sent to the client).
   **RND: about 30-60 ms whatever the value**: fetching 10,000 rows plus 10,000 AES-GCM decryptions
   in Python. That is **about 100× slower than DET for rare values and 20× for common ones.**
4. **Cold:** `buffers_read` > 0 for every scheme (≈ the pages touched: about 70-100 heap pages,
   plus a few index pages). Cold end-to-end is 2-10× the warm latency for plaintext and DET (new
   backend, catalog caches, pages read through the OS cache), but only 1.1-1.5× for RND, where
   client decryption dominates.
5. **Load time:** plaintext about 50 ms; DET and RND about 100-200 ms (encryption + COPY +
   VACUUM ANALYZE).

Numeric guess: index kB plain/det 100/100; warm e2e rank 20 plain/det/rnd 0.4/0.4/45 ms; rank 1 2/2/45 ms; plans seq scan for rank 1-5, bitmap for rank 20.

## Result (added after the run, separate commit)
Measured: `make cost`, local Docker (Windows host), raw data in `results/02_cost.csv` and
`results/02_cost_sizes.csv`.

| scheme | table | index | load |
|---|---|---|---|
| plaintext | 552 kB | **280 kB** | 58 ms |
| deterministic | 712 kB | 104 kB | 68 ms |
| random | 864 kB | none | 63 ms |

| value (rank, selectivity) | scheme | plan | warm e2e | cold e2e | cold buffer reads |
|---|---|---|---|---|---|
| MA (#1, 27.5%) | plain / DET / RND | Bitmap / Bitmap / Seq | 2.08 / 2.17 / 19.85 ms | 5.36 / 5.24 / 38.41 ms | 73 / 88 / 103 |
| FR (#2, 14.2%) | plain / DET / RND | Bitmap / Bitmap / Seq | 1.52 / 1.45 / 18.20 ms | 4.99 / 3.80 / 29.52 ms | 69 / 87 / 103 |
| DE (#5, 5.5%) | plain / DET / RND | Bitmap / Bitmap / Seq | 1.37 / 1.27 / 18.75 ms | 4.16 / 2.37 / 35.88 ms | 67 / 86 / 103 |
| PT (#10, 2.9%) | plain / DET / RND | Bitmap / Bitmap / Seq | 1.08 / 1.34 / 18.31 ms | 3.25 / 5.18 / 40.54 ms | 66 / 83 / 103 |
| NG (#20, 1.5%) | plain / DET / RND | Bitmap / Bitmap / Seq | 0.90 / 1.18 / 18.66 ms | 2.24 / 5.92 / 25.58 ms | 62 / 72 / 103 |

Right or wrong, and why:
1. **Index size: wrong, in an instructive way.** DET is 104 kB as predicted, but the plaintext
   index is **280 kB**, 2.7× bigger. `bt_metap()` (pageinspect) shows
   `allequalimage = false` for the plaintext index: **B-tree deduplication is disabled for
   `char(n)` (bpchar)**, so it stores 10,000 separate entries. The same values in a `text` column
   give an 88 kB index. So the gap comes from the baseline's column type, not from encryption.
   *Threat to validity:* we must compare against a `text` plaintext baseline, or report both.
   Table sizes: right order, close values (552 / 712 / 864 kB, predicted 570 / 680 / 830).
2. **Plans: DET = plaintext for every value: right.** Same histogram in `pg_stats`, same
   estimates, same plan. **Which plan: wrong.** We predicted a Seq Scan for the common values,
   but PostgreSQL uses a **Bitmap Heap Scan even at 27.5%**. Forcing `enable_bitmapscan = off`
   gives the costs: Bitmap 159.9 vs. Seq Scan 189.0. We only counted page reads (64 pages
   either way). A Seq Scan also pays CPU to test all 10,000 rows (10,000 × (0.01 + 0.0025) =
   125 cost units), while the bitmap rechecks only the 2,747 matching rows. On this small table,
   the CPU term decides.
3. **Warm latency:** plaintext ≈ DET: right (within ±0.3 ms, which is noise). Rank 1 at about 2 ms:
   right. Rank 20 at 0.9-1.2 ms instead of 0.4 ms: the floor is the Windows host → Docker network
   round trip, not PostgreSQL (server time 0.13-0.16 ms). **RND: about 19 ms, not 30-60 ms**: AES-GCM in
   `cryptography` is faster than we assumed (about 1.5 µs per decryption). So RND costs **about 9× DET for
   common values and about 16× for rare ones**, not 20-100×. Still flat whatever the value, as
   predicted: the server always returns all 10,000 rows (server time about 0.8 ms; the cost is
   transfer plus client decryption).
4. **Cold:** buffer reads > 0 everywhere: right. RND reads all 103 pages, plaintext and DET
   62-88 (heap pages touched plus index pages). Cold/warm is 1.6-5× for plaintext and DET:
   right. For RND it is 1.4-2.2×, a bit above our 1.1-1.5×: a cold backend also pays to ship
   10,000 rows through a fresh connection.
5. **Load time: wrong for DET and RND.** All three take about 60 ms. Encrypting 10,000 values costs
   only about 10 ms in total, and COPY + VACUUM ANALYZE dominate.

**Takeaways for the paper:** on this table, DET costs the same as plaintext *and* gets exactly
the plaintext plans: the same statistics that make it fast are the ones the attack reads
(experiment 01). RND is about 10-20× slower end to end and does not depend on the value. The
TAG_b defense must land between them, and this runner is ready to measure it.
