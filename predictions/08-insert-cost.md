# 08: Insert cost of encrypted and tagged tables
Date / author: 2026-12-21, Imad Boutbaoucht
Experiment script: `experiments/08_insert_cost.py`
Parameters: five fresh keys and Zipf samples (s=1, 20 countries, 10,000 real rows each).
For each key, load separate RND, DET, TAG, padded TAG and padded TAG with rewrite
tables, using b=2, 4 and 8 for the tag schemes. Insert one known row for each of the
20 countries into every table. The order of schemes is shuffled for each country.
Measure client-observed time from encryption or tagging through the committed SQL
write; exclude initial table loading and post-insert correctness checks. Record
whether padded inserts replace a decoy or grow every group. Use all 2^b groups
for b=2 and 4, and occupied groups for b=8, as in experiments 05 and 06.

## Prediction (committed before the run)

DET, RND and TAG should each be close to a single ordinary PostgreSQL insert.
TAG also computes an HMAC, but the database still writes one row and one B-tree
entry. Padding without rewrite will be slower when it must add one row to every
group than when it replaces one decoy. Padding with rewrite always writes one row
per padded group, and also decrypts and re-encrypts rows. Its cost should grow
with the number of groups, so b=4 and b=8 should cost more than b=2.

Numeric guess for median client-observed insert time: RND and DET under 2 ms,
TAG_2 under 3 ms; padded TAG_2 without rewrite under 20 ms; padded TAG_2 with
rewrite 20-50 ms; padded TAG_4 with rewrite 50-150 ms; padded TAG_8 with rewrite
60-200 ms. The absolute times are uncertain on this machine, so within-run ratios
and write counts are more useful than comparing directly with experiment 06's
lookup times on another host.

## Result (added after the run, separate commit)
Measured: `make insert-cost`, five keys and samples, 20 countries inserted into
each of 11 schemes per run (1,100 timed inserts). The quick check and full run
passed their post-insert lookup checks. Raw observations are in
`results/08_insert_cost.csv`. The database was PostgreSQL 16 in an isolated
Docker container on a Kali Linux laptop with an Intel Core i7-7600U. Client and
database communicated over local TCP. All timings are client-observed; they
exclude initial table creation, loading, ANALYZE and post-insert validation.

The summary uses the median of the 20 inserts within each run, then the median
of those five run medians. The bracketed range is the minimum and maximum run
median. The ratio is the median of five within-run ratios to DET, to reduce host
speed drift. The `writes` column in the CSV counts SQL row writes implied by the
code path; it is not a measurement of WAL bytes or physical I/O.

| Scheme | Median insert [run range] | Median ratio to DET | Insert paths |
|---|---:|---:|---|
| RND | 3.14 ms [1.76–4.61] | 1.1× | 100 ordinary |
| DET | 2.70 ms [1.60–3.52] | 1.0× | 100 ordinary |
| TAG_2 | 3.24 ms [1.86–3.62] | 1.2× | 100 ordinary |
| TAG_4 | 2.79 ms [1.56–4.43] | — | 100 ordinary |
| TAG_8 | 3.02 ms [1.69–3.60] | — | 100 ordinary |
| padded TAG_2 | 26.90 ms [14.42–40.18] | 9.0× | 70 replace, 30 grow |
| padded TAG_4 | 22.54 ms [8.37–25.94] | — | 88 replace, 12 grow |
| padded TAG_8 | 20.22 ms [8.71–26.72] | — | 94 replace, 6 grow |
| padded TAG_2 + rewrite | 35.25 ms [16.20–43.07] | 10.6× | 70 replace, 30 grow |
| padded TAG_4 + rewrite | 50.85 ms [23.72–103.26] | 18.8× | 88 replace, 12 grow |
| padded TAG_8 + rewrite | 57.77 ms [22.01–82.31] | 21.4× | 94 replace, 6 grow |

For plain padding at b=2, the median was 19.71 ms on decoy replacements and
41.12 ms on group growth. These path medians pool the five runs and should not
be treated as paired causal estimates. Group growth writes one row per group;
rewrite also writes one row per group when it replaces a decoy. At b=8 only
occupied groups are padded, averaging 19.2 groups over these five keys.

Right or wrong, and why:

- The order prediction held: single-row RND, DET and TAG inserts were fastest;
  padded inserts cost more, and rewrite cost grew with the group count. The
  median within-run ratio was 10.6× DET for rewrite at b=2 and 21.4× at b=8.
- The absolute predictions for ordinary inserts were low: all three were about
  3 ms in the cross-run summary, not under 2 ms. Timing on this host varied
  materially between runs, as the ranges show.
- Plain padded TAG_2 also exceeded the predicted 20 ms bound (26.90 ms). Even a
  one-row replacement first fetches and decrypts candidate rows to find a decoy.
  A growth event writes to every group. The b=2 rewrite estimate (20–50 ms) and
  b=4 estimate (50–150 ms) covered the results; b=8 landed just below its
  60–200 ms guess.

This measures the current Python client and PostgreSQL implementation, not a
server-only insert or an optimized production insert path. The results are not
directly comparable with experiment 06's lookup times from another machine.
