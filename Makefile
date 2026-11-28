-include .env
export

PSQL := docker compose exec postgres psql -U adm adm_lab

.PHONY: setup up down reset psql check t11-check load test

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
	$(PSQL) -f /scripts/check_env.sql

load:             ## encrypt customers.country client-side into t11.* tables
	uv run python -m t11.load

t11-check:        ## what the server sees for each scheme
	$(PSQL) -f /scripts/t11_check.sql

test:
	uv run pytest -q
