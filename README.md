# LREI-DB: Leakage-Resistant Encrypted Indexing (ADM project T11)

ADM semester project, "Breaking and Defending Database Internals" (Cycle Ingénieur S3, Fall 2026).

**Question.** A column is encrypted *deterministically* so it can still be indexed. What does the
index (and the ciphertext) reveal?

**Seed papers.** Popa et al., *CryptDB*, SOSP 2011 · Naveed, Kamara, Wright, *Inference attacks on
property-preserving encrypted databases*, CCS 2015. Course link: Ch3 Indexing.

**Our angle (draft, see [teammates.md](teammates.md)).** Deterministic encryption keeps the
index usable but leaks value frequencies. We want to keep the encryption **random** and add a very
faint signal (a short keyed tag, possibly noisy) that the index can use but that is as hard as
possible to exploit, then **measure the trade-off** between leakage and index usefulness against
several attacks. The seed papers are a starting point, not a limit.

**Setup.** `customers.country` from `adm_lab` (10,000 rows, 5 countries) is encrypted client-side
under two schemes, and the key never reaches PostgreSQL:

| Table | Scheme | Index on `country_ct` |
|---|---|---|
| `public.customers` | plaintext (baseline) | can be added |
| `t11.customers_rnd` | AES-256-GCM, random nonce | useless |
| `t11.customers_det` | AES-256-SIV, deterministic | B-tree |

## Quick start

Requirements: Docker, [uv](https://docs.astral.sh/uv/).

```bash
make setup      # Python deps
make up         # PostgreSQL 16 + adm_lab + t11 schema (first start: 1-3 min)
make check      # course env check -> "OK: your environment is ready"
make load       # encrypt customers.country into t11.customers_rnd / _det
make t11-check  # what the server sees: distinct ciphertexts, histogram, index plan
make demo       # J2 prototype: frequency attack (RND vs DET, uniform vs skewed) -> % rows recovered
uv run python -m t11.demo --pause   # presentation demo: storage, pg_stats, attack, tag search, padding
make test       # unit tests
```

Port 5432 already in use? Create `.env` with `ADM_PG_PORT=5433` (read by both Docker and Python).
`make reset` wipes the volume and reloads everything. The client key is in `.t11_key` (gitignored),
or you can pass it as hex in `T11_KEY`.

## CI

Every push to `main` and every pull request runs [GitHub Actions](.github/workflows/ci.yml):

| Job | What it checks |
|---|---|
| Lint and lockfile | `uv.lock` is in sync with `pyproject.toml`, `ruff check`, `ruff format --check` (`make lint` locally) |
| Unit tests | `pytest -m "not db"` on Python 3.11 and 3.12 |
| PostgreSQL integration | the real `make up` → `make check` (must print OK) → `make load` → `make t11-check`, then `tests/test_db.py`: dataset checksum, every row encrypted, random = all distinct, deterministic = same histogram as plaintext, decryption with the client key, index usable |
| Project rules | no `.env` / `.t11_key` committed; on PRs, a prediction is never edited or deleted after it was committed, and its Result comes in a later commit than the prediction ([check_predictions.py](.github/scripts/check_predictions.py)) |

`make test` locally runs the DB tests too when the container is up and loaded, and skips them
otherwise. In CI they cannot skip (`T11_REQUIRE_DB=1`). `make format` auto-fixes lint.

## Layout

```
docker-compose.yml   PostgreSQL 16 + pgvector (from the course adm_env), compose project "adm-t11"
init/                01_adm_lab.sql (course data) · 02_t11_schema.sql (our tables)
scripts/             SQL run inside the container (/scripts)
src/t11/             config, crypto schemes, loader
experiments/         one script per experiment -> results/
predictions/         predictions committed BEFORE each run (see predictions/README.md)
results/ figures/    raw measurements and the paper figures
paper/               4-page IEEE/ACM paper + LLM annex
tests/               unit tests
```

## Ethics

All attacks run only on this local Docker setup.
