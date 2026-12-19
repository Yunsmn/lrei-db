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
