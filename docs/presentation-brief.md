# Presentation brief: everything the slides and the demo need

One place for the final presentation (15 min: about 5 min demo, then questions; each of us
explains our own part and one other member's part). All numbers below are from `results/` on
`main`; the prediction files in `predictions/` have the details and what we got wrong.

## The story in five lines

1. **Problem.** Random encryption (RND) hides everything but makes the index useless.
   Deterministic encryption (DET) keeps the index but shows which rows are equal.
2. **Attack.** On skewed data, a frequency attack reads the DET histogram straight from
   PostgreSQL's planner statistics (`pg_stats`, after ANALYZE) and recovers **92%** of rows.
3. **Defense 1, TAG_b.** RND ciphertext + the first *b* bits of an HMAC of the value, indexed.
   Short tags merge countries; the client drops false positives. Exact lookups, but an
   attacker who can insert rows still recovers 51% (b = 2) to 99% (b = 8).
4. **Defense 2, padded TAG_b with rewrite.** Every tag group padded to the same size with decoy
   rows, and one row per group re-encrypted on every insert. At **b = 2** the
   attackers we measured stay **close to chance on the tested runs**: 29.5% of rows, against
   27.9% for guessing the most common country everywhere (details under experiment 05). Cost:
   **1.85× storage** (mean of 10 keys) and about 1.7× the rows per lookup of plain TAG_2.
5. **Trade-off.** One figure: `paper/figures/05-tradeoff.png` (below).

## Setup (for the "what we built" slide)

- PostgreSQL 16 in Docker; encryption and keys only on the client (Python), the server never
  sees a key.
- Data: course DB `adm_lab` (10,000 customers, 5 countries with equal shares) and a skewed
  version, Zipf s = 1 over 20 countries (top country 27-28% of rows), like real data.
- Schemes: plaintext · RND (AES-256-GCM) · DET (AES-256-SIV, B-tree) · TAG_b (AES-GCM + HMAC-SHA256
  tag truncated to *b* bits, B-tree on the tag) · padded TAG_b (+ decoys, + rewrite).
- Attackers: **A1** snapshot / DBA (sees ciphertexts, indexes, `pg_stats`) · **A3** insert
  attacker (inserts 20 rows, one per country, and watches counts; the `xmin` variant also reads
  row versions).
- Method: every prediction committed to git before its experiment runs; CI checks it, and
  reruns the database setup and all tests on every change.

## Results, one table per experiment

**01, frequency attack (A1), 10,000 rows:**

| data | DET | RND | chance |
|---|---|---|---|
| Zipf, 20 countries | **92%** (predicted 91%) | 27% | 27% |
| course data, 5 equal countries | 21% | 20% | 21% |

No skew, nothing to rank: the attack needs skewed data, and real data is skewed.

**02, cost of one equality lookup:** DET is as fast as plaintext (about 2 ms) with the same
query plan; RND about 19 ms, **9-16× slower** (whole table sent and decrypted). DET index
104 kB vs 112 kB for the plaintext text column. For the defense slides use experiment 06: same
kind of lookup, but every scheme measured in one run.

**03, tag structure (Malek), mean of 20 sample and key pairs:** at 2 bits almost no country is
alone in its tag (0.5% of the countries); at 8 bits 94.5% are (= leak like DET). Figure:
`paper/figures/03-tag-key-grouping.png`. It shows the share of *rows* in single-country tags,
which is grouping, not recovery.

**04, TAG_b works (Younes):** 0 missed rows in 90 runs. Means of 10 keys, countries out of 20:

| b | distinct tags | countries alone | rows wasted per lookup |
|---|---|---|---|
| 2 | 4.0 | 0.1 | 82% |
| 3 | 7.5 | 1.8 | 71% |
| 4 | 11.3 | 5.2 | 53% |
| 5 | 14.2 | 9.3 | 39% |
| 8 | 19.6 | 19.2 | 4% |

**05, padding (Younes), share of rows recovered, mean of 10 keys, chance 28%:**

| b | scheme | storage | A1 frequency | A3 inserts | A3 + row versions | rows per lookup |
|---|---|---|---|---|---|---|
| 2 | TAG | 1.00× | 31% | 51% | 51% | 2,798 |
| 2 | padded | 1.85× | 11% | 11% | **30%** | 4,636 |
| 2 | **padded + rewrite** | **1.85×** | **11%** | **11%** | **11%** | 4,636 |
| 4 | TAG | 1.00× | 45% | 77% | 77% | 1,113 |
| 4 | padded + rewrite | 5.48× | 7% | 7% | 7% | 3,427 |
| 8 | TAG | 1.00× | 79% | 99% | 99% | 535 |
| 8 | padded + rewrite (occupied groups) | 5.45× | 6% | 6% | 6% | 2,824 |

- The table has raw means. For padded + rewrite at b = 2 that is 10.7%, from 0% to 44.2% in
  single runs: one lucky match of the top country is worth 28 points.
- Below chance is expected: with equal group sizes, matching groups to countries is a random
  guess. The best real strategy is then to ignore the tags and guess the top country. So the
  trade-off figure counts each run as at least chance, which gives **29.5% against 27.9%
  chance**. Say "close to chance on the tested runs", not "better than random encryption".
- Padding **without** rewrite fails against row versions: overwriting a decoy is an UPDATE,
  and the new row version (`xmin`) sits in the inserted country's group.
- A bug we found and fixed: decoys were first written after the real rows, so reading the
  heap in order separated them (100% real rows first). Now shuffled before `COPY`, with a test.
- 0 missed rows and 0 decoys returned to the caller in all 150 tables.
- A larger *b* only makes padding more expensive; the protection comes from the padding.

**06, lookup time (Youssef), mean over 5 keys, warm cache, end to end:**

| scheme | rows sent | time | against RND |
|---|---|---|---|
| DET | 500 | 3.4 ms | 20.7× faster |
| TAG, b = 8 | 540 | 7.2 ms | 9.7× faster |
| TAG, b = 2 | 3,056 | 25.4 ms | 2.8× faster |
| **padded + rewrite, b = 2** | 5,283 | **40.5 ms** | **1.8× faster** |
| RND | 10,000 | 70.1 ms | 1.0× |

- Padded TAG_2 is 12× slower than DET: the client pays for every row it receives and decrypts.
- These are other keys and samples than experiment 05, so the rows per lookup differ a little.
- Not measured: the cost of an insert.

**07, insert attacker on DET (Younes), 10 keys and samples:** 20 inserts identify all 20
ciphertexts, so A3 recovers **100%** of rows in all 10 runs. On the same tables the frequency
attack averages 87.2% (80.8% to 93.8%). The 92% of experiment 01 is one sample, so say so if asked.

## The trade-off figure

![Leakage vs. lookup cost](../paper/figures/05-tradeoff.png)

`paper/figures/05-tradeoff.png`, made by `uv run python experiments/05_tradeoff_figure.py`
from `results/01_frequency_attack.csv` and `results/05_padded_tag.csv`. Reading it:
x = rows sent to the client per lookup (cost), y = rows recovered by the strongest attacker we
ran on that scheme (leakage), counted as at least chance, since an attacker can always just
guess the top country. DET is top left (cheap, leaky), RND bottom right (safe, every lookup
sends all 10,000 rows). TAG_b slides between them as *b* changes. Padded + rewrite sits **close
to chance, near RND, for about half of the rows RND sends**; b = 2 is its cheapest point in
storage.

## What we do not hide (limitations slide)

- The search pattern: the same query always asks for the same tag.
- Probing: many repeated inserts of one country (a rate limit helps; not measured).
- Storage details we have not checked: the heap-order bug shows the engine keeps information
  the SQL view hides.
- Cost: 1.85× storage and about 1.7× rows per lookup at b = 2; counts and sums must filter
  decoys on the client.
- Related work: tags and padding are known ideas (hash buckets: Hacıgümüş 2002, Damiani 2003;
  padded groups: Cui et al. P-McDb, Veil SIGMOD 2024). Our part is building them into a
  standard PostgreSQL and measuring them against the same attackers.

## Live demo

```bash
make setup && make up                 # first time: 1-3 min
uv run python -m t11.demo --pause     # Enter between steps, about 1 s in total
make pad                              # experiment 05 in full, about 1.5 min
```

`t11.demo` has five steps:

1. What the server stores: DET repeats, TAG does not.
2. What `pg_stats` gives the attacker.
3. The frequency attack on DET and on TAG.
4. A search for MA through the tag index: rows returned, false positives dropped, 0 missed.
5. An attacker who inserts one known customer. With TAG one group grows, so the country's group
   is known; with padding and rewrite every group changes the same way. MA is still found.

The key is new each run, so the numbers change. The storage factor in step 5 is for that one key
(1.32× to 2.45× in 7 runs); the 1.85× on the slides is the mean of 10 keys.

## Who explains what (proposal, adjust as you like)

| part | owner | also explains it |
|---|---|---|
| attack (exp 01, 03, insert attacker) | Malek | Younes |
| TAG and padding (exp 04, 05) | Younes | Malek |
| setup, cost, CI (exp 02, 06) | Youssef | Imad |
| demo (five steps, ready) | to decide who runs it | Youssef |
| paper assembly | Youssef (done, #29) | everyone checks their own section |

Imad's checked figures and speaking notes for the setup and cost segment are in
[`imad-defense-review.md`](imad-defense-review.md). This is preparation after the
paper hand-in; the speaking assignments above still need agreement from the team.
