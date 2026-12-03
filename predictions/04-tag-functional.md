# 04: TAG_b, what the server sees and what a lookup wastes, vs b
Date / author: 2026-12-03, Younes (defender)
Experiment script: experiments/04_tag_functional.py
Parameters: Zipf s=1 over K=20 countries, 10,000 rows, 10 runs (fresh sample AND fresh key per
run), b in {1, 2, 3, 4, 5, 6, 8, 12, 16}, one lookup per distinct value.

## Prediction (committed before the run)
We expect the tag column to behave like K=20 balls thrown into 2^b bins by a keyed hash
(HMAC is a PRF, so tags are uniform and independent of the value frequencies), because:

- distinct tags ≈ 2^b · (1 − (1 − 2^-b)^20)
- values alone in their tag (exposed to frequency analysis exactly as under DET)
  ≈ 20 · (1 − 2^-b)^19
- a lookup also returns the rows of the ≈ (K−1)/2^b other values that share its tag, so the
  share of returned rows the client throws away is fp ≈ 1 − 1 / (1 + (K−1)/2^b)

| b | distinct tags | singleton values | fp rate |
|---|---|---|---|
| 1 | 2.0 | 0.0 | 90% |
| 2 | 4.0 | 0.1 | 83% |
| 3 | 7.4 | 1.6 | 70% |
| 4 | 11.6 | 5.9 | 54% |
| 5 | 15.0 | 10.9 | 37% |
| 6 | 17.3 | 14.8 | 23% |
| 8 | 19.3 | 18.6 | 7% |
| 12 | 20.0 | 19.9 | ~0% |
| 16 | 20.0 | 20.0 | ~0% |

False negatives: exactly 0 for every b and run (every row holding v carries tag(v)).

Numeric guess, the defender's decision: the useful range is b = 2..4. At b ≥ 6 most values sit
alone in their tag and TAG_b leaks almost as much as DET; at b = 1 each lookup returns about half
the table. Where we expect the formula to be off: the fp rate is an average over values, and Zipf
skew makes it swing between runs (a frequent value sharing the tag of a rare one makes the rare
value's lookup almost all false positives), so we expect a wide spread at b = 3..5.

## Result (added after the run, separate commit)
Measured (10 runs, results/04_tag_functional.csv; mean over runs, [min-max]):

| b | distinct tags | singleton values | fp rate | false negatives |
|---|---|---|---|---|
| 1 | 2.0 | 0.0 | 90.2% (median) | 0 |
| 2 | 4.0 | 0.0 | 82.6% (median) | 0 |
| 3 | 7.5 | 1.8 [0-4] | 70.8% [63.9-78.0] | 0 |
| 4 | 11.3 | 5.2 [2-8] | 52.8% [34.9-62.6] | 0 |
| 5 | 14.2 | 9.3 [6-12] | 39.1% [25.2-62.2] | 0 |
| 6 | 17.3 | 14.8 [11-18] | 21.8% [4.1-45.1] | 0 |
| 8 | 19.6 | 19.2 [18-20] | 4.4% [0.0-22.6] | 0 |
| 12, 16 | 20.0 | 20.0 | 0.0% | 0 |

Right or wrong, and why:
- **Right:** the means follow the balls-into-bins formulas within about one value or a few
  points at every b, and there are 0 false negatives over all 90 measurements. Tags behave like
  a uniform keyed hash that knows nothing about the value frequencies, as expected from HMAC.
- **Right, and larger than expected:** the spread. At b = 6 the fp rate ranges from 4% to 45%
  between runs, and at b = 5 from 25% to 62%. It depends on *which* values collide: a frequent
  value (MA ≈ 28% of rows) sharing the tag of a rare one turns the rare value's lookup into
  mostly false positives. The defense's cost is therefore a property of the key as much as of b.
- **Looked wrong, but wasn't: the b = 8 median** (0% fp, 20 singletons vs. predicted 7% and 18.6).
  At b = 8 a collision among 20 values happens in only some runs (4/10 here, about 1 − e^(−190/256)
  ≈ 52% in theory), so the median is the no-collision case. The mean (4.4%, 19.2) matches.
  Lesson for the paper: report means and spread for this experiment, not the median alone.
- **Decision (defender):** the sweep for the attack and benchmark uses b = 2, 3, 4, 5 (plus 8 as a
  "nearly DET" reference). Below 2, every lookup returns about half the table; at 6 and above,
  three quarters or more of the values sit alone in their tag and leak like DET.
