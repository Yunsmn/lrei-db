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
Measured:
Right or wrong, and why:
