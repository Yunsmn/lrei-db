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
   rows, and one row per group re-encrypted on every insert. At **b = 2** no attacker we
   measured does better than **chance** (guessing the most common country, 28%): following
   the tags gives 11%. Cost: **1.85× storage** and about 1.7× the rows per lookup of plain TAG_2.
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
104 kB vs 112 kB for the plaintext text column.

**03, tag structure (Malek):** at 2 bits every tag holds several countries; at 8 bits 18 of 20
countries sit alone in their tag (= leak like DET). Figure: `paper/figures/03-tag-grouping.png`.

**04, TAG_b works (Younes):** 0 missed rows in 90 runs.

| b | distinct tags | countries alone | rows wasted per lookup |
|---|---|---|---|
| 2 | 4.0 | 0.0 | 83% |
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

- Below chance is expected: with equal group sizes, matching groups to countries is a random
  guess. The best real strategy is then to ignore the tags and guess the top country (28%), so
  say "no better than chance", not "better than random encryption". Single runs vary a lot
  (0% to 44% at b = 2): one lucky match of the top country is worth 28 points.
- Padding **without** rewrite fails against row versions: overwriting a decoy is an UPDATE,
  and the new row version (`xmin`) sits in the inserted country's group.
- A bug we found and fixed: decoys were first written after the real rows, so reading the
  heap in order separated them (100% real rows first). Now shuffled before `COPY`, with a test.
- 0 missed rows and 0 decoys returned to the caller in all 150 tables.
- A larger *b* only makes padding more expensive; the protection comes from the padding.

## The trade-off figure

![Leakage vs. lookup cost](../paper/figures/05-tradeoff.png)

`paper/figures/05-tradeoff.png`, made by `uv run python experiments/05_tradeoff_figure.py`
from `results/01_frequency_attack.csv` and `results/05_padded_tag.csv`. Reading it:
x = rows sent to the client per lookup (cost), y = rows recovered by the strongest attacker we
ran on that scheme (leakage), counted as at least chance, since an attacker can always just
guess the top country. DET is top left (cheap, leaky), RND bottom right (safe, every lookup
sends all 10,000 rows). TAG_b slides between them as *b* changes. Padded + rewrite sits **at
chance, like RND, for about half of RND's cost**; b = 2 is its cheapest point in storage.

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

`t11.demo` shows, in four steps: what the server stores (DET repeats, TAG does not), what
`pg_stats` gives the attacker, the frequency attack on DET vs TAG, and a search for MA through
the tag index (rows returned, false positives dropped, 0 missed). The attack numbers change a
little per run (fresh key each time). It does not show padding yet: adding a padded table and
the insert attacker as a step 5 is the open demo task.

## Who explains what (proposal, adjust as you like)

| part | owner | also explains it |
|---|---|---|
| attack (exp 01, 03, insert attacker) | Malek | Younes |
| TAG and padding (exp 04, 05) | Younes | Malek |
| setup, cost, CI (exp 02) | Youssef | Imad |
| demo (step 5: padding) | Imad, or whoever takes it | Youssef |
| paper assembly | to decide | everyone checks their own section |
