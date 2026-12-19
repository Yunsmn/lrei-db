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

Measured independently on an isolated PostgreSQL instance:
[170 aggregate observations](../results/03_database_group_validation.csv),
covering 85 configurations before and after an ordinary client write.

| Scheme | Configurations | Observations | Result |
|---|---:|---:|---|
| RND and DET | 10 | 20 | All observed group counts matched the prediction. |
| TAG | 25 | 50 | All loads and writes preserved the expected real-row count and occupied groups. |
| Padded TAG and padded TAG with rewrite | 50 | 100 | Every observed padded group had equal size before and after the write. |

The stored-row total stayed constant in 22 of the 50 padded configurations.
In the remaining 28 it increased by one row per group. All 150 tagged and
padded observations passed the authorized lookup-count checks. No per-customer
data or per-tag membership was recorded. These results validate the predicted
grouping and padding behavior on the tested data.

I replayed the CSV exactly and passed 44 targeted tests, including the database
padding tests. With a local synthetic PostgreSQL instance running (the isolated
instance used port 55432), the replay command in PowerShell is:

```powershell
$env:ADM_PG_PORT = '55432'
uv run --locked python experiments/03_validate_database_groups.py --runs 5 --rows 1000 --seed 1 --out results/03_database_group_validation.csv
```
