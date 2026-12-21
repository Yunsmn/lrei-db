# Imad's defense preparation and result check (21 December 2026)

This review is post-hand-in work for issue #19, prepared with Codex. It checks
claims already published by the team; it does not claim authorship of the
experiments or the submitted paper.

## Figures checked against recorded results

| Claim used in the paper and slides | Source and calculation | Checked value |
|---|---|---:|
| DET snapshot attack, original skewed sample | `results/01_frequency_attack.csv`, Zipf DET | 92.24% |
| RND baseline, same sample | `results/01_frequency_attack.csv`, Zipf RND | 27.47% |
| DET insert attack, ten runs | mean `a3_recovered_pct` in `results/07_det_insert_attack.csv` | 100% |
| DET snapshot attack, same ten runs | mean `a1_recovered_pct` in experiment 07 | 87.24% |
| TAG with two-bit tags, ten runs | mean `a3_count_recovered_pct` in `results/05_padded_tag.csv` | 51.27% |
| Padded TAG with rewrite, two bits | mean `overhead` in experiment 05 | 1.85x stored rows |
| Padded TAG with rewrite, two bits | mean of each run's maximum of chance, A1, A3 and A3 with row versions | 29.53% |
| DET lookup, warm cache | mean `end_to_end_ms` in `results/06_tag_cost.csv` | 3.36 ms |
| RND lookup, warm cache | mean `end_to_end_ms` in experiment 06 | 70.06 ms |

Where shown, the paper and slides round these values. The 92.24% and 87.24% DET
scores are from **different samples**. The 10.66% raw mean for padded TAG at two
bits is not the best attack score: an attacker can always ignore the tags and guess
the most common country. The plotted 29.53% applies that chance floor to **each
run before averaging**. Lookup times come from a different experiment and set of
keys than the storage and recovery figures.

## My proposed speaking segment: setup and lookup cost

The team should agree who says each part. If I present the setup and cost section,
I can use this short script with the full slides or the three-slide result figure:

> We used the course's 10,000-customer table and a skewed version with 20 countries.
> PostgreSQL 16 runs in Docker. Encryption, decryption and the keys stay on the
> Python client; PostgreSQL receives ciphertext and, for the tag scheme, a short
> search tag. We compare a lookup end to end, including transfer and client work.
> Deterministic encryption takes about 3.4 milliseconds, but its indexed counts
> leak values. Random encryption hides that equality signal but sends all 10,000
> rows and takes about 70 milliseconds. Two-bit TAG sends about 3,056 rows and
> takes 25.4 milliseconds. Padding plus rewrite sends about 5,283 rows and takes
> 40.5 milliseconds. That is the cost of bringing the attacks we measured close
> to chance; insert cost was not measured.

For CI, explain only what the workflow checks: lint, unit tests, database setup
and integration tests, quick experiment runs, secret-file exclusion, and prediction
order on pull requests. CI reruns functionality; it does not reproduce the full
published benchmark on every push.

## Questions I should be ready to answer

- **Why does DET leak?** Equal countries have equal ciphertexts. `pg_stats` exposes
  their frequencies, which can be ranked against a known country distribution.
- **Why does TAG still return the right rows?** Every value gets a stable keyed tag.
  The B-tree fetches the entire matching tag group; the client decrypts and filters
  false positives. The measured runs reported no missed rows.
- **Why isn't a short tag enough?** An attacker who inserts a known country sees
  which tag group's count rises, then learns the country's group.
- **Why pad and rewrite?** Equal group sizes remove the visible count difference.
  Shuffling avoids a physical row-order clue. Rewriting one row per group on every
  insert avoids identifying the target group through PostgreSQL row versions.
- **What remains open?** Search patterns, repeated-insert probing, other storage
  traces and insert latency were not established by these experiments.
