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
Measured:
Right or wrong, and why:
