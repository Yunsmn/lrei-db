# 03: independent PostgreSQL grouping and padding validation

Date / author: 2026-12-19, Malek Awlaqi
Experiment script: `experiments/03_validate_database_groups.py`

Parameters: local, isolated PostgreSQL 16; five public fixture keys, five
independent 1,000-row synthetic Zipf samples (20 countries, exponent 1), and the
existing tag lengths 2, 3, 4, 5 and 8. Each setting is checked after loading and
after an ordinary authorized client insertion of one existing synthetic value.
For padding, use all groups at lengths 2–5 and occupied groups at length 8,
matching experiment 05. Output records contain aggregate group sizes and lookup
correctness counts only.

## Prediction

- RND should create one distinct ciphertext group for every row; DET should
  create one group for every distinct value in the sample. Adding an existing
  value should add one row and keep the number of DET groups unchanged.
- Each unpadded TAG table should have at most $2^b$ visible groups and exactly
  as many real rows as the sample. An authorized insertion of an existing value
  should add one row and leave the number of occupied groups unchanged.
- With padding (including the rewrite variant), every visible group should
  have the same row count, both before and after the ordinary insertion. The
  total number of stored rows should grow by either zero or one row per group.
  Every authorized TAG and padded TAG lookup should return the expected number
  of real rows.

These are independent functional and aggregate grouping checks. The recorded
data do not estimate the percentage of plaintext rows an observer can recover.

## Result
