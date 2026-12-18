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
