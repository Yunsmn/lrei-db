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
Measured:
Right or wrong, and why:
