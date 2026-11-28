# ADM course environment

PostgreSQL 16 in Docker, with the course database `adm_lab` already loaded. Everyone gets the
same data, so your numbers match the slides.

| Table | Rows |
|---|---|
| `customers` | 10,000 |
| `products` | 200 |
| `orders` | 500,000 (check value: `sum(amount) = 27532426.91`) |

The full instructions are in **Lab 0 — Moving to Docker** (PDF on Canvas).

## Daily commands (run them in this folder)

```bash
docker compose up -d --wait                          # start (first time: download + load, 1-3 min)
docker compose exec postgres psql -U adm adm_lab     # open psql (quit with \q)
docker compose exec postgres psql -U adm adm_lab -f /scripts/check_env.sql   # check the environment
docker compose stop                                  # stop, data is kept
docker compose restart postgres                      # restart = empty buffer pool (cold cache)
docker compose down -v && docker compose up -d --wait   # RESET: delete the data and reload it
```

- Lab `.sql` files: put them in `scripts/`, then run `... psql -U adm adm_lab -f /scripts/<file>.sql`.
- Python / Jupyter: `psycopg.connect("host=127.0.0.1 port=5432 dbname=adm_lab user=adm password=adm")`.
- Port 5432 already used (a local PostgreSQL)? Stop the local server, **or** create a file `.env`
  in this folder with the line `ADM_PG_PORT=5433`, and use port 5433 in Python.
- From Chapter 11: `docker compose --profile nosql up -d` also starts Redis and MongoDB.
