-include .env
export

PSQL := docker compose exec postgres psql -U adm adm_lab
# non-interactive variant for scripts (also works in CI, where there is no TTY); stops on SQL errors
PSQL_RUN := docker compose exec -T postgres psql -U adm adm_lab -v ON_ERROR_STOP=1

.PHONY: setup up down reset psql check t11-check load demo cost cost-quick pad tag-cost tradeoff det-insert insert-cost test lint format

setup:            ## install Python deps into .venv
	uv sync

up:               ## start PostgreSQL (first time: download + load, 1-3 min)
	docker compose up -d --wait

down:             ## stop, data is kept
	docker compose stop

reset:            ## delete the data volume and reload adm_lab from scratch
	docker compose down -v && docker compose up -d --wait

psql:
	$(PSQL)

check:            ## course environment check (expects OK)
	$(PSQL_RUN) -f /scripts/check_env.sql

load:             ## encrypt customers.country client-side into t11.* tables
	uv run python -m t11.load

demo:             ## J2 prototype: frequency attack on random vs deterministic, uniform vs skewed data
	uv run python experiments/01_frequency_attack.py

cost:             ## experiment 02: lookup cost, index size, plans, cold vs warm (restarts postgres)
	uv run python experiments/02_cost.py

cost-quick:       ## experiment 02 smoke run as in CI (3 reps, 2 values), results to a temp dir
	uv run python experiments/02_cost.py --quick --out-dir "$${TMPDIR:-/tmp}/t11-cost-quick"

pad:              ## experiment 05: padded TAG_b vs frequency and insert attackers, storage
	uv run python experiments/05_padded_tag.py

tag-cost:         ## experiment 06: lookup cost and storage of TAG_b and padded TAG_b (restarts postgres)
	uv run python experiments/06_tag_cost.py

tradeoff:         ## figure: leakage vs lookup cost for every scheme -> paper/figures/05-tradeoff.png
	uv run python experiments/05_tradeoff_figure.py

t11-check:        ## what the server sees for each scheme
	$(PSQL_RUN) -f /scripts/t11_check.sql

det-insert:       ## experiment 07: insert attacker on deterministic encryption
	uv run python experiments/07_det_insert_attack.py

insert-cost:      ## experiment 08: client-observed insert cost, including padded rewrites
	uv run python experiments/08_insert_cost.py

test:             ## unit tests + DB tests (DB tests are skipped if the container is not up/loaded)
	uv run pytest -q

lint:             ## same checks as CI
	uv run ruff check .
	uv run ruff format --check .

format:           ## auto-fix lint and formatting
	uv run ruff check --fix .
	uv run ruff format .
