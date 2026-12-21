# Team plan

> Status (18 Dec): roles below are the ones we work with. Final deadline: 4-page paper + repo,
> **19 Dec at midnight**. Decisions on shared matters (scope, threat model, metrics, shared
> interfaces) need 3 of 4 of us. The defense design (tag size, padding) is the defender's call.

## 0. Who does what (current)

| Member | GitHub | Role | Owns | Tracking issue |
|---|---|---|---|---|
| Malek Awlaqi | malekawlaqi | Attacker | frequency attack, insert attacker, attacks on TAG_b and padded TAG_b, baseline leakage section | #6 |
| Younes Menfalouti | Yunsmn | Defender | TAG_b, padded TAG_b, defense design + limitations sections | #7 |
| Youssef Aouzah | Youssef-AOUZAH | Builder & evaluator | Docker, CI, cost benchmark, figures, reference checks | #8 |
| Imad Boutbaoucht | IBoutbaoucht | Writer & editor (proposed) | assembles and edits the 4-page paper, related work, LLM annex, final consistency check | #19 |

Imad has joined the repo. The role above was a proposal and was not confirmed before the hand-in.
Youssef assembled the paper and the annex (#29, #44).
On 21 Dec, Imad prepared a post-hand-in result check and defense explanation with
Codex in [`docs/imad-defense-review.md`](docs/imad-defense-review.md).
This does not change the authorship of the submitted experiments or paper text.

## 1. The project in one paragraph

Topic T11: a column of `adm_lab` (`customers.country`) is encrypted. **Random** encryption
hides everything but makes the index useless. **Deterministic** encryption (the scheme the topic
gives us: `E(MA)` is always the same value) keeps the index usable but leaks how often each
value appears, which is enough for a frequency attack. Our idea for the defense: **keep the random
encryption and add a very faint signal (a short keyed tag) that the index can use but that is as
hard as possible to exploit.** We don't claim it's unbreakable. A signal the server can index
on is a signal an attacker can see, so we **measure the trade-off**: how much leaks vs. how
useful the index stays.

## 2. Schemes we compare

| Scheme | Index usable? | What the server (attacker) sees | Status |
|---|---|---|---|
| plaintext | yes | everything | built: `public.customers` |
| random, AES-GCM | no | nothing | built: `t11.customers_rnd` |
| **deterministic, AES-SIV** (`E(MA)` always the same) | yes | exact value frequencies | built: `t11.customers_det` (the topic's scheme, the baseline the attack breaks) |
| tag, *b* bits, plus random ciphertext | yes, with false positives | merged frequencies | built: `src/t11/tag.py`, experiment 04 |
| padded tag (decoy rows), plus random ciphertext | yes, with more rows sent | equal-sized tag groups | built: `src/t11/tag_pad.py`, experiment 05 |
| tag + noise (randomized response) | yes, with some misses | blurred frequencies | not built, padding was used instead |

The topic's starting papers are only a starting point. We are not limited to them.

## 3. Roles (proposed)

| | Role | Member | Owns | First deliverable |
|---|---|---|---|---|
| **A** | Attacker | TBD | Several attack types. Start: frequency attack on the deterministic scheme. Then attacks on the tag schemes (noisy-count estimation), access-pattern attacks (which rows a query returns), cross-column correlation. | "% of rows recovered" on `customers_det` |
| **B** | Defender | TBD | The tag scheme: tag length *b*, noise level *p*, salting; why it leaks less. Works closely with A: each defense version gets attacked. | tagged table + search function |
| **C** | Builder & evaluator | TBD | Docker setup, **index performance in PostgreSQL** (query time, index size, EXPLAIN, when the planner drops the index, cold vs. warm cache), the experiment runner, all curves, fact-checking every reference, list of weak points and threats to validity. | performance table for plaintext / random / deterministic (possible **today**) |

- **Writing: open question.** The defender is *not* the writer (too much for one person).
  Option 1: everyone writes the section on their own part, and one person does the final edit.
  Option 2: C writes, since C already compiles all results. **To decide.**
  The handout names the role "Defender & writer", so we should tell the teacher at J2 how we split it.
- **C does not wait for A and B.** C already has 3 schemes to measure, can build the runner and
  figure scripts on placeholder numbers, and can check references. A's and B's results plug in
  later. C must own a real technical part (the performance study) so they can answer the
  defense question "explain your own part".

## 4. How we stay unblocked

- **Shared interfaces, frozen early.** Change one only after telling the others.
  - scheme: `encrypt(value) -> bytes`, `search_tokens(value) -> list[bytes]`
  - attack: `attack(counts: dict[bytes, int], aux: dict[str, float]) -> dict[bytes, str]`
  - results: one CSV format, so every figure comes from C's scripts.
- **A can work without the database:** attacks are just math on counts, so A can build on
  simulated counts first.
- **Sync points:** Sunday evening (Monday demo runs end to end) · Wednesday (full run: every
  scheme × every attack × cost) · Thursday (defense rehearsal).

## 5. Monday 30 Nov (J2) checklist

- [ ] 1-page proposal: seed paper summary (3-5 lines, our words), threat model, a hypothesis
      that could turn out wrong, measurement plan, roles
- [ ] prototype runs live: deterministic table, then frequency attack, then "% recovered"
- [ ] skewed data (adm_lab countries are ~uniform, around 2,000 each, so a frequency attack can't work as is)
- [ ] every member has commits in the repo
- [ ] every member can explain the attack in 1 minute
- [ ] our proposed reduced scope (T11 is FFF, so scope gets agreed at J2):
      **must** = deterministic baseline + tag scheme without noise + frequency attack + cost
      · **stretch** = noise + noisy-count attack · **if time** = access-pattern / correlation attacks

## 6. Rules (from the handout)

- **Predict before you measure:** commit `predictions/NN-*.md` *before* each run (template in
  `predictions/README.md`). Wrong predictions that we explain earn points.
- **References are checked:** each fake or misquoted reference costs -1/20. C verifies every one.
- **LLM use:** log it as you go (we need an annex + one case where the LLM was wrong).
- **Git:** one branch per person, small commits, merge often. History must show all of us
  working over time.
- **Attacks only on our local Docker setup.** Otherwise the grade is 0.

## 7. Understanding the whole project

At the defense, each of us explains our own part **and another member's part**.
Proposed explain-pairs: A explains B's defense · B explains C's measurements · C explains A's attack.
With four members: Malek explains the defense, Younes the measurements, Youssef the attacks,
Imad the attacks and the defense (as the editor he reads every part).

## 8. Candidate references (all must be verified before use)

- Popa et al., CryptDB, SOSP 2011 (seed)
- Naveed, Kamara, Wright, Inference attacks on property-preserving encrypted databases, CCS 2015 (seed)
- Hacıgümüş, Iyer, Li, Mehrotra, Executing SQL over encrypted data in the database-service-provider model, SIGMOD 2002 (bucketization, close to our tag idea)
- Lacharité, Paterson, Frequency-smoothing encryption, IACR ToSC 2018
- Islam, Kuzu, Kantarcioglu, Access pattern disclosure on searchable encryption, NDSS 2012
- Cash, Grubbs, Perry, Ristenpart, Leakage-abuse attacks against searchable encryption, CCS 2015
