# LREI-DB team execution plan

This is my coordination proposal for our remaining work. It becomes our working agreement after
the team reviews it and we merge the coordination PR.

## Command structure

- **I coordinate the work and own the attack experiments:** @malekawlaqi
- **I need @Yunsmn to own the defense implementation.**
- **I need @Youssef-AOUZAH to own evaluation and integration.**

You can make routine technical choices inside your assigned work. Stop and ask me about the
decisions listed under **Decisions I need to approve**.

## Rules that prevent overlap

1. One task branch and one draft PR per member. Never commit directly to `main`.
2. A member edits only the paths assigned to that role. Request cross-role changes in the
   coordination PR before editing another owner's paths.
3. Every PR starts as a draft and stays small enough to review. Push at the end of each completed
   step, not only at the end of the project.
4. Rebase or merge the latest `main` before asking for final review. Do not force-push after another
   member has started reviewing without warning them.
5. Experiment predictions must be committed before their results. Existing CI enforces this.
6. Raw results are never hand-edited. Figures and paper tables must be generated from committed CSV.
7. All attacks run only against the local Docker environment.

## Shared contracts — freeze these first

These contracts allow the three branches to progress independently:

```python
# scheme contract
encrypt(value: str) -> bytes
decrypt(ciphertext: bytes) -> str
search_tokens(value: str) -> list[bytes]

# attack contract
attack(counts: dict[bytes, int], aux: dict[str, float]) -> dict[bytes, str]

# result contract
one CSV row = one experiment × dataset × scheme × parameter set × run
```

The TAG table exposes `id`, `name`, `country_ct`, and `country_tag`. The tag column is indexed.
The client searches by tag, decrypts candidates, and removes false positives.

Ask me before changing any of these contracts.

## My work — baseline, attack experiments, and coordination

Branch: `feat/malek-tag-attacks`

Owned paths:

- `src/t11/attack.py`
- `src/t11/data.py`
- `experiments/01_frequency_attack.py`
- `experiments/03_tag_attack.py`
- `tests/test_attack.py`
- `predictions/03-*`, `results/03_*`, attack figures
- Paper sections: threat model, attacks, security results

### Step 1 — baseline and experiment repair

- Record the proposal result and review each baseline PR on its own merits.
- Take ownership of the frequency-attack code from PR #3.
- Change repeated runs to use newly sampled datasets, not only fresh keys.
- Add parameters for sample seed, domain size `K`, Zipf skew `s`, and row count.
- Add tests for ties, uniform data, skewed data, empty histograms, and incomplete statistics.

Deliverable: a draft PR that reproduces the DET/RND baseline and shows real spread across samples.

### Step 2 — attack the TAG defense

- Consume the frozen TAG result contract; do not edit defense-owned code.
- Implement an attack on aggregate tag buckets using the public distribution.
- Report row recovery, distinct-value recovery, chance baseline, and unresolved ambiguity.
- Run the agreed matrix over tag sizes and independently sampled datasets.

Deliverable: raw CSV plus tests, with the prediction committed before results.

### Step 3 — results and coordination

- Produce the leakage-versus-tag-size figure.
- Write the threat model, attack method, and security-results sections.
- Review @Yunsmn's defense claims and ensure none claim zero leakage.
- Decide the questions listed under **Decisions I need to approve**.

Deliverable: reviewed security narrative and a short presentation segment.

## @Yunsmn — what I need you to do

Branch: `feat/younes-tag-defense`

Owned paths:

- `src/t11/tag.py`
- `src/t11/crypto.py` for defense-related additions
- `src/t11/tag_store.py`
- `init/03_tag_schema.sql`
- `tests/test_tag.py`
- `tests/test_tag_db.py`
- `predictions/04-*`, functional results for experiment 04
- Paper sections: defense design, implementation, security limitations

### Step 1 — minimum TAG baseline

- Implement random AES-GCM ciphertext plus an independent HMAC-derived tag.
- Truncate the tag to configurable `b` bits, including non-byte-aligned values.
- Implement `encrypt`, `decrypt`, and `search_tokens` using the frozen contract.
- Keep the encryption key and tag key separate and client-side.
- Unit-test round trips, randomized ciphertexts, stable tags, collisions, and tamper rejection.

Deliverable: a draft PR containing a pure-Python TAG implementation and tests.

### Step 2 — PostgreSQL lookup

- Add the tagged table and B-tree index.
- Implement loading and indexed lookup.
- Decrypt all candidates and remove false positives on the client.
- Prove with integration tests that the basic TAG scheme has no false negatives.

Deliverable: an end-to-end command that loads data and performs a correct TAG lookup.

### Step 3 — parameter support and documentation

- Support the tag-size matrix after I approve it.
- Document what the server sees and what the scheme does not protect.
- Write the defense, implementation, and limitations paper sections.
- Review @Youssef-AOUZAH's benchmark integration for correct scheme use.

Deliverable: stable interface for attacks and cost measurements.

Do not implement noisy/randomized tags until the basic TAG scheme is merged and I explicitly
approve the extra scope.

## @Youssef-AOUZAH — what I need you to do

Branch: `feat/youssef-tag-evaluation`

Owned paths:

- `experiments/02_cost.py`
- `experiments/05_tradeoff.py`
- `scripts/plot_*.py`
- `figures/`
- `Makefile`
- `.github/workflows/ci.yml`
- Cost/trade-off predictions and results
- Paper sections: methodology, performance, threats to validity, reproducibility

### Step 1 — stabilize existing baselines

- Open a benchmark-only PR from `main` using a standalone synthetic fixture. Link PR #4 for context
  and carry over the prediction and results in separate commits in that order. Track this in #8.
- Add a plaintext `text` baseline so index-size comparisons are fair; retain `char(2)` only as a
  documented PostgreSQL type effect.
- Keep the existing DET/RND cost results reproducible.
- Add a quick CI mode separate from the full local experiment.

Deliverable: corrected and reproducible plaintext/RND/DET benchmark.

### Step 2 — integrate TAG without owning its implementation

- Consume @Yunsmn's frozen scheme/search interface.
- Extend the benchmark across approved `b` values.
- Measure warm and PostgreSQL-cold latency, server time, rows sent to the client, false positives,
  table/index size, load time, buffer activity, and selected query plan.
- Use the same sample and query values for every scheme.

Deliverable: committed cost CSV with prediction-first history.

### Step 3 — figures and reproducibility

- Generate leakage, latency, false-positive, and index-size figures from raw CSV.
- Generate the final leakage-versus-performance trade-off figure.
- Maintain CI, one-command reproduction, and the verified reference list.
- Write the measurement, performance, threats-to-validity, and reproducibility sections.

Deliverable: complete figures and reproducible result pipeline.

## Dependency requests

- @Yunsmn: I need the minimal TAG contract and test vector before you implement the database layer.
  This lets me and @Youssef-AOUZAH integrate without waiting for the full defense.
- I will publish the final security metric column names before the first TAG result run so
  @Youssef-AOUZAH can build the combined trade-off plot.
- @Youssef-AOUZAH: I need the corrected cost CSV schema before TAG integration so @Yunsmn can
  expose every parameter required by the benchmark.

If a dependency is late, use a fixture or stub that follows the frozen contract. Do not copy or
reimplement another member's production code.

## Pull request and merge order

Existing work:

1. PR #2 is merged. It contains the corrected proposal and rebuilt PDF.
2. The benchmark can proceed in its own PR from `main`, tracked in #8. PR #4 stays as a reference
   for the original benchmark and its results.
3. Review PR #3 separately. The benchmark PR has no dependency on it.

New work:

1. Merge the contract-only commit from the defense PR when all three members approve it.
2. Merge the completed TAG defense.
3. Rebase and merge the attack PR.
4. Rebase and merge the evaluation/figure PR.
5. Open one final paper/release PR; all three members review it.

No PR merges with failing CI, missing prediction history, or a decision I have not resolved.

## Thirty-minute check-in protocol

While actively working, each member posts a compact update in their draft PR every 30 minutes:

```text
DONE: <commit, test, or result completed>
NEXT: <one concrete action for the next 30 minutes>
BLOCKED: <none, or @mention + exact input needed>
DECISION: <none, or “I need your decision about: ...”>
```

These are progress checkpoints, not promises to invent progress. If no code changed, report what was
investigated and the next experiment. Stop the cadence outside an active work session.

## Decisions I need to approve

Stop and ask me before any of the following:

1. Changing the threat model or attacker knowledge.
2. Changing the mandatory schemes or removing a baseline.
3. Selecting the final tag-size matrix or adding noisy tags.
4. Changing security metrics or the primary success criterion.
5. Interpreting an unexpected result as a security conclusion.
6. Changing frozen interfaces or CSV contracts.
7. Expanding scope beyond the mandatory TAG experiment.
8. Merging a PR with known test failures or unresolved review objections.

Routine choices such as function names, internal helpers, test organization, formatting, and
plot colors are owned by the responsible member and do not require approval.

## Definition of done

Each member must finish all of the following for their role:

- Production code with tests.
- A committed prediction followed by separately committed results.
- Raw reproducible data and at least one paper figure/table.
- Their assigned paper sections.
- Review of one other member's technical work.
- Ability to explain their own part and one other member's part during the defense.

