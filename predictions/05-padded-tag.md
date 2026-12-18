# 05: Padded TAG_b against the frequency and insert attackers, and what it costs
Date / author: 2026-12-18, Younes (defender)
Experiment script: experiments/05_padded_tag.py (`make pad`)
Parameters: Zipf s=1 over K=20 countries, 10,000 rows, 10 runs (fresh sample and fresh key per
run), b in {2, 3, 4, 5, 8}; three tables per b: `tag` (TAG_b as merged in #9), `pad` (equal
tag groups, decoy overwrite on insert), `pad_rewrite` (pad + one row re-encrypted per group on
every insert). All 2^b groups are padded for b <= 5, only the occupied ones for b = 8. Attackers
A1 (frequency attack on `pg_stats` of `country_tag`), A3_count (20 inserts, watches counts),
A3_xmin (same inserts, also reads `xmin`). Chance = always guess MA = 27.8%.

**Honesty note.** Before writing this I ran a smoke test to check the code: one run, K = 5,
500 rows, b = 2 and 8. It showed that `pg_stats` keeps a full MCV list for the equal padded
groups (so A1 reads them from the planner, with no scan), and 0 false negatives and 0 decoys
returned. Its recovery numbers are for 5 countries and 500 rows, so they don't carry over to
the numbers below. Storage numbers below build on Youssef's estimates in #11 (300 random keys).

## Prediction (committed before the run)
We expect padding to remove everything the server learns from group **sizes**, and nothing
else, because every padded group has exactly the same row count in the table and so in
`pg_stats`, and an insert changes either no count or every count by one.

1. **A1 (frequency attack on tags).**
   - `tag`: grows with b toward DET (92% in exp 01), since more countries sit alone in their
     tag (exp 04). Guess: b = 2 ≈ 33%, 3 ≈ 40%, 4 ≈ 50%, 5 ≈ 60%, 8 ≈ 85-90%.
   - `pad`, `pad_rewrite`: **below chance.** All counts are equal, so rank matching maps groups
     to countries in byte order, which is a random guess: ≈ (p_1 + ... + p_m) / 2^b with m =
     min(2^b, 20): b = 2 ≈ 14%, 3 ≈ 9%, 4 ≈ 6%, 5 ≈ 3%, 8 ≈ 5%. The best this attacker can do
     is to ignore the tags and guess MA (27.8%).
2. **A3_count (insert attacker on counts).**
   - `tag`: each insert shows the country's tag, so the attacker knows the full grouping.
     Guess (Youssef's random-key means in #11): b = 2 ≈ 51%, 3 ≈ 67%, 4 ≈ 79%, 5 ≈ 85%,
     8 ≈ 98%.
   - `pad`, `pad_rewrite`: **same as A1 on the padded table**: the 20 inserts teach nothing.
3. **A3_xmin (insert attacker who reads row versions).**
   - `tag`: same as A3_count (one new row, in the country's group).
   - `pad` without rewrite: **padding is broken here.** Overwriting a decoy is an UPDATE, so the
     new row version (new `xmin`) sits in the country's group. The exception is the largest
     group: it has no decoy, so its inserts take the "every group +1" path and stay hidden. So
     we expect A3_count on `tag` minus most of the largest group's top country (usually MA,
     27.8%): b = 2 ≈ 25-30%, 4 ≈ 50%, 8 ≈ 70%. Far above chance from b = 4 on.
   - `pad_rewrite`: back to the padded A1 level: every insert writes one row in every group.
4. **Storage (total rows / real rows).** All groups (b <= 5): b = 2 ≈ 1.8×, 3 ≈ 2.7×,
   4 ≈ 4.8×, 5 ≈ 9× (2^b groups, each as big as the largest, which is at least MA's 27.8%).
   Occupied only: 1.8×, 2.6×, 3.7×, ≈ 4.3×, and 5.4× at b = 8. Table and index bytes grow in
   proportion to rows.
5. **Lookup cost (rows returned).** `tag`: falls with b (about 2,900 at b = 2 to about 500 at
   b = 8, from exp 04's false-positive rates). `pad`: every lookup returns a whole padded group,
   **about 2,800-4,500 rows at every b** (≈ 4,500 at b = 2, ≈ 2,800 at b = 8, about MA's own
   row count). So with padding, every search costs as much as a search for the most common
   country, and a larger b no longer makes lookups cheaper.
6. **Correctness:** 0 false negatives after the inserts and 0 decoys returned, every run.

Numeric guess, in one line: at b = 2 padding costs about 1.8× storage and 1.5× rows per lookup,
and drops A1 and A3_count from about 33% / 51% to below chance; A3_xmin needs the rewrite.
Where we expect to be wrong: the A1 values for `tag` (no formula, just a guess), and the spread
of storage at b = 3-5, which depends on which countries share the largest group.

## Result (added after the run, separate commit)
Measured: `make pad`, 10 runs, raw data in `results/05_padded_tag.csv` (1 min 27 s). Means over
runs; chance (always guess MA) = 28.1% on these samples.

**A first run found a bug in my loader, so this is the second run.** The first run (same
script, commit df129f0) gave the same picture, but while reading it I saw that `COPY` wrote the
real rows first and the decoys after, grouped by tag. Ids were shuffled, the physical order was
not: the first 10,000 rows in `ctid` order were 100% real, so a snapshot attacker reading the
heap in order could drop the decoys and undo the padding. Fixed in a5fc50a (rows are shuffled
before `COPY`, a test checks it) and the script now reports `real_in_first_n_pct`. We did not
predict this leak. It is the same kind as the MVCC one: the storage engine keeps information
the SQL view hides.

| b | variant | rows ×  | real in first N (heap) | A1 | A3 count | A3 xmin | rows per lookup |
|---|---|---|---|---|---|---|---|
| 2 | tag | 1.00 | 100% | 31.3% | 51.3% | 51.3% | 2,798 |
| 2 | pad | 1.85 | 55.1% | 10.7% | 10.7% | 29.6% | 4,636 |
| 2 | pad_rewrite | 1.85 | 55.1% | 10.7% | 10.7% | 10.7% | 4,636 |
| 3 | tag | 1.00 | 100% | 40.4% | 65.8% | 65.8% | 1,734 |
| 3 | pad | 3.09 | 34.0% | 9.8% | 9.8% | 46.3% | 3,864 |
| 3 | pad_rewrite | 3.09 | 34.0% | 5.2% | 5.2% | 5.2% | 3,864 |
| 4 | tag | 1.00 | 100% | 45.3% | 77.3% | 77.3% | 1,113 |
| 4 | pad | 5.48 | 18.9% | 6.7% | 6.7% | 49.9% | 3,427 |
| 4 | pad_rewrite | 5.48 | 18.9% | 5.5% | 5.5% | 5.5% | 3,427 |
| 5 | tag | 1.00 | 100% | 55.3% | 85.6% | 85.6% | 834 |
| 5 | pad | 10.64 | 9.7% | 12.8% | 12.8% | 68.9% | 3,328 |
| 5 | pad_rewrite | 10.64 | 9.7% | 7.5% | 7.5% | 7.5% | 3,328 |
| 8 | tag | 1.00 | 100% | 79.2% | 98.6% | 98.6% | 535 |
| 8 | pad (occupied groups) | 5.45 | 18.5% | 3.6% | 3.6% | 70.7% | 2,824 |
| 8 | pad_rewrite (occupied) | 5.45 | 18.5% | 5.8% | 5.8% | 5.8% | 2,824 |

Storage, mean [min-max] over the 10 keys: all groups 1.85× [1.43-2.40] at b = 2, 3.09×
[2.31-4.80] at b = 3, 5.48× [4.38-6.88] at b = 4, 10.6× [8.8-13.8] at b = 5; occupied groups
only 1.85×, 2.84×, 3.88×, 4.94×, and 5.45× [5.12-5.98] at b = 8. Table 1.0 MB unpadded vs
1.6 MB (b = 2) to 8.0 MB (b = 5); tag index 93 kB vs 147 kB (b = 2). `pg_stats` kept a full MCV
list in every run (all 2^b groups visible to A1 with no scan). 0 false negatives and 0 decoys
returned over all 150 tables.

Right or wrong, and why:
1. **A1 on `pad`: right, below chance at every b** (3.6-12.8% vs 28.1%). With equal counts the
   rank matching is a random guess. **b = 5 is higher than our 3%:** with 32 groups and 20
   countries, 12 groups get no country, and when MA's group is one of them (12/32 of the
   time) the attacker's fallback "guess MA" gets MA's rows: 0.375 × 27.8% ≈ 10%. That is the
   fallback rule, not a leak, and it is still below chance. Single runs vary a lot (0% to 44% at
   b = 2), because one lucky match of MA is worth 28 points. `pad` and `pad_rewrite` differ
   slightly at b = 3-5 because ANALYZE samples 30,000 rows, so the equal counts get small
   random differences that change the ranking.
2. **A1 on `tag`: roughly right at low b, too high at high b.** 31 / 40 / 45 / 55 / 79% vs our
   33 / 40 / 50 / 60 / 85-90%. Rank matching on tags is weaker than we thought when several
   countries of similar size share tags: a tag's count is the sum of its countries, so the
   ranking of tags and countries often disagrees.
3. **A3_count: right.** `tag` 51 / 66 / 77 / 86 / 99%, as Youssef's estimates in #11. On
   `pad`, the inserts add nothing to A1: identical numbers.
4. **A3_xmin on `pad`: right, padding alone fails against row versions.** 30 / 46 / 50 / 69 /
   71%, close to our 25-30 / - / 50 / - / 70%: about `tag`'s A3 minus the largest group, as
   predicted. **With `pad_rewrite` it goes back to the A1 level** (5-11%).
5. **Storage: right shape, a bit higher than our guesses** (1.85 / 3.09 / 5.48 / 10.6× vs
   1.8 / 2.7 / 4.8 / 9×). The largest group is bigger than MA alone more often than we assumed.
   Padding all 2^b groups stops making sense from b = 4; padding only the occupied groups
   stays near 5.5× (close to per-country padding, 5.6×) and shows how many groups are in use.
6. **Lookup cost: right.** `pad` returns 4,636 rows at b = 2 down to 2,824 at b = 8, about the
   largest group, so every search costs as much as a search for MA, whatever b.
7. **Correctness: right.** 0 false negatives, 0 decoys returned.

**Conclusion for the paper.** Padded TAG_b with rewrite at **b = 2** is the useful point: it
takes A1 and both insert attackers below chance for 1.85× storage and about 1.7× the rows per
lookup of unpadded TAG_2. Larger b only makes padding more expensive, and the security comes
from the padding, not from b. What padding does not hide: the search pattern, probing by
repeated inserts, and any storage detail we have not checked (as the heap order showed).
