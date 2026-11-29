## What and why

<!-- One or two lines. Which role / part (A attacker, B defender, C builder & evaluator)? -->

## How it was checked

<!-- Commands you ran (make test, make t11-check, an experiment script...) and what you saw. -->

## Checklist (rules from the handout, see teammates.md §6)

- [ ] CI is green (lint, unit tests, PostgreSQL integration, project rules)
- [ ] Experiment results in this PR? Their `predictions/NN-*.md` was committed **before** the run,
      and the Result was added in a separate commit (CI checks this)
- [ ] Shared interfaces (`encrypt`, `search_tokens`, `attack`, results CSV) unchanged, or the team was told
- [ ] New references verified (author, title, venue, year), no fake or misquoted citation
- [ ] LLM use for this change logged for the annex
- [ ] Attacks run only against our local Docker setup
