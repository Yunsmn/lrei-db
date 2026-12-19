# 06: Lookup cost and storage of TAG_b and padded TAG_b
Date / author: 2026-12-19, Youssef Aouzah (builder & evaluator); reasoning drafted with an LLM assistant, logged for the annex
Experiment script: experiments/06_tag_cost.py (`make tag-cost`)
Parameters: Zipf s=1, K=20, seed 42, 10,000 rows (the sample of experiment 02); 5 fresh keys;
schemes plaintext `text`, DET, RND, TAG_b and padded TAG_b for b = 2, 3, 4, 5, 8; every one of the
20 countries searched; 5 warm repetitions (median), schemes in random order inside each
repetition; cold buffer reads for ranks 1, 2, 5, 10, 20 with the first key. Averages give every
searched country the same weight.

**Honesty note.** Before writing this I ran `--quick` once to check the code (1 key, 1
repetition, b = 2 and 8). It printed, as end-to-end means: plaintext 2.9 ms, DET 2.9, RND 74, TAG_2
29, TAG_8 7.1, padded b=2 46, padded b=8 26; and 13 of 20 index plans for TAG_2. Rows per lookup and
storage are also known from experiment 05. So the levels below are **not blind**; b = 3, 4, 5, the
spread over keys, the cold reads and the linear model are.

## Prediction (committed before the run)
We expect the client to pay for **rows received**, not for the index: each row costs one transfer
and one AES-GCM decryption, whatever the scheme, while the server finds them in about 1 ms.

1. **Latency is linear in the rows sent.** For RND, TAG and padded TAG, end to end ≈ 2-4 ms + about
   7-8 µs per row on this host. From experiment 05's rows per lookup: TAG b = 2 / 3 / 4 / 5 / 8 ≈
   24 / 16 / 11 / 9 / 7 ms; padded ≈ 37 / 31 / 28 / 27 / 23 ms; RND ≈ 75 ms; DET ≈ plaintext ≈ 3 ms.
2. **Order:** plaintext ≈ DET < TAG_8 < TAG_5 < TAG_4 < TAG_3 < TAG_2 < padded (any b) < RND.
   Padded TAG_2 is about **2× faster than RND** and 10-15× slower than DET.
3. **Server time is a small part** of it: under 2 ms for every scheme, under 5% of end to end for
   RND and padded.
4. **Plans.** DET, plaintext, TAG_b for b ≥ 4 and all padded tables always use the index (a padded group is 1/4
   of the table at most). TAG_2 does not always: when a tag group holds more than about 55% of the
   table, the sequential scan (128 pages + 10,000 rows ≈ 253 cost units) is cheaper than the bitmap
   scan (≈ 128 + 200 × the fraction), so the planner drops the index. That needs MA and other frequent
   countries in the same tag, so it depends on the key: 5-25% of the TAG_2 lookups, and at most a few
   at b = 3.
5. **Key spread:** large at small b (TAG_2 mean per key varies by about 1.5×), under 1.2× for DET,
   plaintext and RND, where the key changes nothing.
6. **Storage.** The tag index costs no more than the plaintext one (about 90-110 kB against 112 kB:
   1-byte tags, deduplicated). Padded tables grow with the number of rows: ≈ 1.9 / 3.1 / 5.5 / 10.6 /
   5.4× the TAG_b table. Loading grows the same way, since every decoy is encrypted.
7. **Cold buffer reads:** DET, TAG and RND read nearly the whole table (about 70-110 pages) because
   matching rows are scattered over every page. Padded tables read more the larger they are: about
   200 pages at b = 2 and **about 900 at b = 5**, so padding with a large b is the worst case for I/O.
8. **Correctness:** 0 lookups with a wrong number of ids.

Numeric guess, in one line: TAG_2 ≈ 24 ms, padded TAG_2 ≈ 37 ms, RND ≈ 75 ms, DET ≈ 3 ms.
Where we expect to be wrong: the absolute times (this laptop varied 2-4× between days), and the
share of sequential scans at b = 2.

## Result (added after the run, separate commit)
Measured: `make tag-cost` (full run, 5 keys), local Docker on the Windows host, raw data in
`results/06_tag_cost.csv` (1,300 warm and 65 cold lookups) and `results/06_tag_cost_sizes.csv`.
Means over the 5 keys and the 20 searched countries:

| scheme | rows stored | table | index | rows sent | server | end to end | speedup over RND, per key [min-max] | cold reads, MA |
|---|---|---|---|---|---|---|---|---|
| plaintext | 1.00× | 480 kB | 112 kB | 500 | 0.25 ms | 3.4 ms | 20.5× [16-22] | 59 |
| DET | 1.00× | 632 kB | 112 kB | 500 | 0.24 ms | 3.4 ms | 20.7× [16-23] | 78 |
| TAG_8 | 1.00× | 792 kB | 106 kB | 540 | 0.25 ms | 7.2 ms | 9.7× [6.8-10.7] | 98 |
| TAG_5 | 1.00× | 792 kB | 102 kB | 812 | 0.30 ms | 9.1 ms | 7.7× [6.4-8.6] | 98 |
| TAG_4 | 1.00× | 792 kB | 104 kB | 1,119 | 0.38 ms | 11.1 ms | 6.2× [5.2-7.5] | 98 |
| TAG_3 | 1.00× | 792 kB | 102 kB | 1,732 | 0.49 ms | 15.1 ms | 4.6× [3.6-5.0] | 98 |
| TAG_2 | 1.00× | 792 kB | 91 kB | 3,056 | 0.75 ms | 25.4 ms | 2.8× [2.5-3.1] | 94 |
| padded b=8 (occupied) | 5.59× | 4,266 kB | 486 kB | 2,858 | 1.30 ms | 23.8 ms | 2.9× [2.7-3.1] | 516 |
| padded b=5 | 9.45× | 7,310 kB | 784 kB | 2,954 | 1.61 ms | 24.6 ms | 2.8× [2.6-3.1] | 844 |
| padded b=4 | 5.12× | 3,958 kB | 426 kB | 3,198 | 1.42 ms | 26.0 ms | 2.7× [2.2-3.0] | 438 |
| padded b=3 | 2.72× | 2,086 kB | 221 kB | 3,396 | 1.16 ms | 27.4 ms | 2.6× [2.1-2.8] | 221 |
| padded b=2 | 2.11× | 1,634 kB | 157 kB | 5,283 | 1.32 ms | 40.5 ms | 1.8× [1.5-2.3] | 212 |
| RND | 1.00× | 784 kB | none | 10,000 | 1.29 ms | 70.1 ms | 1.0× | 93 |

Right or wrong, and why:
1. **Linear in the rows sent: right, but only after removing the host's drift.** The host's speed
   moved by 2× between keys (RND 48 to 99 ms), so the raw fit is weak (3.9 ms + 6.8 µs per row,
   R² = 0.64). Divided by RND's time under the same key, the 55 scheme × key means fit
   **0.06 + 0.95 × (rows sent / 10,000)**, R² = 0.996. The client pays for rows, whatever the scheme.
2. **Order: partly wrong.** Plaintext ≈ DET < TAG_8 < ... < TAG_2 holds, but padded b = 5 and 8 land next
   to TAG_2 (24-25 ms against 25), not above it: they send about as many rows (2,900 against 3,056).
   Padded b = 2 is 1.8× faster than RND (predicted 2×) and 12× slower than DET (predicted 10-15×).
3. **Server time: right for the order of magnitude** (under 2 ms everywhere). Its share is 1.8% for
   RND and 3-7% for padded tables, a bit over the 5% we predicted for b = 4, 5 and 8.
4. **Plans: wrong on the share.** 30 of 100 TAG_2 lookups used a sequential scan (predicted 5-25%), and
   none at b ≥ 3 (predicted a few at b = 3). The switch happened between 40% of the table (3,964 rows,
   index) and 49% (4,940 rows, sequential), not at 55%: our estimate left out the random page reads of
   the index itself. **A very short tag can make its own index useless**, for frequent and rare
   countries alike, since NG also gets a sequential scan when it shares MA's tag. Every padded lookup used the
   index, because decoys make the table larger and a group is at most 1/4 of it.
5. **Key spread: wrong as we wrote it.** Raw means vary by 1.4-2.2× for every scheme, DET and RND
   included, because of the host, not the key. Rows sent is the clean measure: TAG_2 2,708-3,370 and
   padded b = 2 3,845-6,392 over the 5 keys.
6. **Storage: right.** Tag indexes are no larger than the plaintext one (91-106 kB against 112 kB).
   Padded tables are 2.1 / 2.6 / 5.0 / 9.2 / 5.4× the TAG table (predicted 1.9 / 3.1 / 5.5 / 10.6 / 5.4×).
   Padded b = 2 stores 2.11× the rows here [1.54-2.56], against 1.85× [1.43-2.40] over
   experiment 05's 10 keys and samples: five keys are few, so the paper keeps 1.85×.
7. **Cold reads: right.** 78-98 pages for DET, TAG_b and RND at MA, 212 for padded b = 2 and 844 for b = 5.
8. **Correctness: right.** 0 lookups with a wrong number of ids.

**Conclusion for the paper.** The price of hiding values is rows sent to the client. Padded TAG_2
keeps the index and is still about 1.8× faster than fetching everything, but 12× slower than DET.
A larger b buys padded lookups up to 2.9× over RND, at 5-9× the storage and cold I/O.

**Threats to validity.** Host drift (above). Client decryption is single-threaded Python over a local
socket, so a faster client or a slow network would change the slope. Cold means an empty PostgreSQL
buffer pool; the OS page cache is kept. Server times are single EXPLAIN ANALYZE runs. Insert cost,
where the rewrite variant pays, is not measured.
