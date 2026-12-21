# LREI-DB: leakage of indexes on encrypted columns in PostgreSQL

Semester project for Advanced Data Management (Cycle Ingénieur S3, Fall 2026), topic T11
"Indexes on encrypted columns", course chapter 3 (indexing).

**Paper:** [`paper/main.pdf`](paper/main.pdf) (4 pages)

**Team:** Malek Awlaqi, Younes Menfalouti, Youssef Aouzah, Imad Boutbaoucht

## The question

If a client encrypts a column before it reaches the database, the database administrator and
anyone who steals a backup can no longer read it. But the choice of encryption also decides
whether the column can still be indexed:

- **Random encryption (RND)** gives a different ciphertext every time, hiding the equality and
  frequency patterns of the tested column. A ciphertext index cannot support equality lookup on
  the original value, so our implementation fetches and decrypts the whole table.
- **Deterministic encryption (DET)**, as in CryptDB, gives the same ciphertext for the same value.
  A B-tree works as usual, but the server sees how often each value occurs, and Naveed et al.
  showed that frequencies alone are enough to decode real data.

We wanted to know how much of the index we can keep while giving the attacker less, and we
measured it in an unmodified PostgreSQL 16 on a skewed `country` column (10,000 customers,
20 countries, Zipf distribution).

## Main results

| Scheme | Strongest recorded recovery score | Rows sent per lookup | Lookup time | Stored-row factor |
|---|---|---|---|---|
| DET | 100% (A3) | 500 | 3.4 ms | 1× |
| TAG, b = 8 | 99% | 540 | 7.2 ms | 1× |
| TAG, b = 2 | 51% | 3,056 | 25.4 ms | 1× |
| **Padded TAG, b = 2, with rewrite** | **29.5%** (close to chance) | 5,283 | 40.5 ms | 1.85× |
| RND | 27.5% (chance) | 10,000 | 70.1 ms | 1× |

Chance means always guessing the most common country (about 28% of rows). Recovery comes from
experiments 01, 05 and 07. The RND row uses the measured A1 baseline. A3 on DET recovered 100% of
rows in 10 of 10 runs (experiment 07), while A1 averaged 87.24% on the same ten samples. The
fixed-sample DET A1 score in experiment 01 was 92.24%. Lookup times come from experiment 06
(means over 5 keys, warm cache, end to end). The stored-row factor is relative to the number of
real rows, with padded storage from experiment 05 (10 keys and samples). At b = 2, padded TAG
with rewrite has a raw mean recovery
of 10.7% (range 0–44.2%); counting each run as at least chance gives 29.5% against the 27.9%
reference.

![Leakage against lookup cost](paper/figures/05-tradeoff.png)

The trade-off figure uses the recorded DET A3 result from experiment 07, the RND baseline
from experiment 01 and the TAG and padding results from experiment 05. The dashed reference
is the mean largest-class share across the ten samples in experiment 07.

What we learned:

1. **PostgreSQL exposes the DET histogram on our test data.** After `ANALYZE`, `pg_stats` lists the
   ciphertext frequencies for the tested low-cardinality column without scanning the table.
   A frequency attack on it recovers 92% of rows (we predicted 91%).
2. **Short tags help against a snapshot, not against inserts.** TAG_b stores the value with RND
   and indexes the first b bits of an HMAC of the value. Countries share tags, so the server
   only sees merged counts. But an attacker who can insert rows watches which tag count grows
   and learns the whole grouping: 51% of rows at b = 2, 99% at b = 8.
3. **Padding with rewrite reduces measured recovery.** Each padded tag group is filled with decoy rows up to
   the size of the largest one, and an insert either overwrites a decoy of its group or adds a
   row to every group. At b = 2, the strongest recorded score for padding with rewrite stays close
   to chance across the tested runs, for 1.85× stored rows on average.
4. **The storage engine leaked twice, after the encryption was already right.** Our first padded
   table stored the decoys after the real rows, so the physical row order (`ctid`) separated
   them. And overwriting a decoy is an `UPDATE`: MVCC gives the new row version a fresh `xmin`
   in the inserted value's group. The fix is to shuffle rows on load and to rewrite one row per
   group on every insert.
5. **With padding, larger tags showed no clear privacy gain on the tested runs.** They can reduce
   lookup latency, while padding all 2^b groups costs 10.6× stored rows at b = 5. We recommend
   b = 2 for its lower storage cost on our data.

## Schemes

| Table | Scheme | Index |
|---|---|---|
| `public.customers` | plaintext (course data) | can be added |
| `t11.customers_rnd` | AES-256-GCM, random nonce | useless |
| `t11.customers_det` | AES-256-SIV, deterministic | B-tree on the ciphertext |
| `t11.customers_tag` | AES-256-GCM + first b bits of HMAC-SHA256 | B-tree on the tag |
| built by experiment 05 | TAG + decoy rows, equal tag groups | B-tree on the tag |

Keys never reach PostgreSQL. TAG keys are derived from the master key with HKDF, separately
from the RND and DET keys. A tag lookup returns every row of the tag's group; the client
decrypts them and drops the other countries and the decoys. No lookup in our experiments missed a row.

## Attackers

| | Who | Sees | Can do |
|---|---|---|---|
| A1 | stolen backup, curious DBA | every row, indexes, `pg_stats`, once | nothing, offline |
| A2 | live observer | the same, over time, including row versions | watch |
| A3 | user of the application | what A2 sees | insert rows and watch what changes |

The results report A1 and A3, including a separate A3 condition with row-version visibility.
There is no standalone measured A2 recovery rate.

## Method

The course asks us to predict before we measure. Every experiment has a file in
[`predictions/`](predictions/) committed **before** its run, with the result added in a later
commit. CI checks that order on every pull request. Wrong predictions are kept and explained.

| # | Experiment | Run with | Owner |
|---|---|---|---|
| 01 | frequency attack on DET and RND, uniform and skewed data | `make demo` | Youssef |
| 02 | cost of an equality lookup: plans, index size, cold and warm | `make cost` | Youssef |
| 03 | how TAG groups countries, over many samples and keys | `experiments/03_*.py` | Malek |
| 04 | TAG_b works: distinct tags, false positives, no misses | `experiments/04_tag_functional.py` | Younes |
| 05 | padded TAG against the frequency and insert attackers, storage | `make pad` | Younes |
| 06 | lookup cost and storage of TAG and padded TAG | `make tag-cost` | Youssef |
| 07 | insert attacker on DET | `make det-insert` | Younes |
| 08 | client-observed insert cost, including padded rewrites | `make insert-cost` | Imad (post-hand-in) |

Raw results are in [`results/`](results/), and the paper's tables are recomputed from these CSV
files. `make tradeoff` redraws the figure above. Experiment 08 is a post-hand-in
follow-up and is not part of the submitted paper or its figure.

### Insert-cost follow-up (experiment 08)

On an isolated local PostgreSQL 16 container, we timed 20 client-observed inserts
per scheme over five fresh keys and synthetic 10,000-row samples. Each time includes
encryption, database calls and the committed write, but excludes initial loading and
the subsequent correctness check. The table reports the median of each run's median;
the host's speed varied between runs. It is not directly comparable to the paper's
lookup times, which were measured on another machine.

| Scheme | Median insert | Median ratio to DET within the same run |
|---|---:|---:|
| RND | 3.14 ms | 1.1× |
| DET | 2.70 ms | 1.0× |
| TAG, b = 2 | 3.24 ms | 1.2× |
| padded TAG, b = 2 | 26.90 ms | 9.0× |
| padded TAG with rewrite, b = 2 | 35.25 ms | 10.6× |
| padded TAG with rewrite, b = 4 | 50.85 ms | 18.8× |
| padded TAG with rewrite, b = 8 (occupied groups) | 57.77 ms | 21.4× |

At b = 2, plain padding replaced a decoy in 70 of 100 inserts and grew every
group in 30; the latter path was slower. Rewriting adds one database write per
padded group, including the inserted row. These are costs of this Python and SQL
implementation on one host, not a general PostgreSQL performance claim. The raw
per-insert measurements and prediction comparison are in
[`results/08_insert_cost.csv`](results/08_insert_cost.csv) and
[`predictions/08-insert-cost.md`](predictions/08-insert-cost.md).

## Running it

You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
make setup      # Python dependencies
make up         # PostgreSQL 16 + adm_lab + our schema (first start: 1-3 min)
make check      # course environment check, prints "OK: your environment is ready"
make load       # encrypt customers.country into the RND, DET and TAG tables
make t11-check  # what the server sees for each scheme

uv run python -m t11.demo --pause   # live demo, 5 steps (below)
uv run python -m t11.demo_guided --pause  # same story with commands, live output and explanations

make demo       # experiment 01
make cost       # experiment 02 (restarts PostgreSQL)
make pad        # experiment 05, about 1.5 min
make tag-cost   # experiment 06 (restarts PostgreSQL)
make insert-cost # experiment 08, insert timing and correctness checks
make tradeoff   # the trade-off figure
make test       # unit tests, plus DB tests when the container is up
```

The demo shows: (1) what the server stores under DET and TAG, (2) what `pg_stats` gives the
attacker, (3) the frequency attack on DET and on tags, (4) a search through the tag index, and
(5) an insert attacker against TAG and against padded TAG. The key is new on every run, so the
numbers move a little.

The guided version uses the same `t11.demo_*` tables and core operations, and prints only
the client/attacker commands and their outputs. Presenter explanations are separate in
[`docs/demo-guided-speaker-notes.md`](docs/demo-guided-speaker-notes.md). Both versions
are one-key demonstrations; the recorded experiments supply the reported averages.

Port 5432 already taken? Put `ADM_PG_PORT=5433` in `.env` (read by Docker and Python).
`make reset` wipes the volume and reloads everything. The client key is in `.t11_key`
(gitignored), or pass it as hex in `T11_KEY`.

## Repository layout

```
docker-compose.yml   PostgreSQL 16 (from the course adm_env), compose project "adm-t11"
init/                course data, RND/DET schema, TAG schema
scripts/             SQL run inside the container
src/t11/             crypto schemes, TAG and padded TAG, attacks, loader, demo
experiments/         one script per experiment, writes to results/
predictions/         predictions, committed before each run
results/             raw measurements (CSV)
paper/               paper, figures, proposal
docs/                defense design notes, slides (presentation.html)
tests/               unit and database tests
```

## CI

Every push and pull request runs [GitHub Actions](.github/workflows/ci.yml): lint and lockfile
check, unit tests on Python 3.11 and 3.12, a full PostgreSQL run (`make up`, `check`, `load`,
then the database tests and quick runs of the experiments), and the project rules: no `.env`
or `.t11_key` committed, and predictions committed before their results
([check_predictions.py](.github/scripts/check_predictions.py)).

## Limitations

- Padding does not hide the search pattern (which group a query reads), and repeated inserts of
  one value can reveal how many decoys its group had left.
- We checked row order and row versions, but not the WAL, dead tuples or index page splits.
- The data is synthetic, with one size and one skew, on one laptop. The attackers are the ones
  we built; a smarter one may do better. The submitted paper did not time inserts;
  the separate experiment 08 follow-up measures this implementation on another host.

## References

- R. A. Popa et al. CryptDB: protecting confidentiality with encrypted query processing. SOSP 2011.
- M. Naveed, S. Kamara, C. V. Wright. Inference attacks on property-preserving encrypted databases. CCS 2015.
- E. Damiani et al. Balancing confidentiality and efficiency in untrusted relational DBMSs. CCS 2003.
- S. Cui et al. Privacy-preserving searchable databases with controllable leakage. arXiv 1909.11624.
- S. Han et al. Veil: a storage and communication efficient volume-hiding algorithm. Proc. ACM Manag. Data, 2023.

The full list is in the paper.

## Ethics

All attacks run only against our own local Docker database.
