-- ADM course: environment check (Lab 0). Run it with:
--   docker compose exec postgres psql -U adm adm_lab -f /scripts/check_env.sql
-- Copy the whole output into your Canvas submission.
\pset footer off
SELECT version();
SHOW shared_buffers;                                            -- expected: 128MB
SELECT (SELECT count(*) FROM customers) AS customers,           -- expected: 10000
       (SELECT count(*) FROM products)  AS products,            -- expected: 200
       (SELECT count(*) FROM orders)    AS orders,              -- expected: 500000
       (SELECT sum(amount) FROM orders) AS checksum;            -- expected: 27532426.91
SELECT string_agg(extname, ', ' ORDER BY extname) AS extensions FROM pg_extension;
                                                                -- expected: pageinspect, pg_buffercache, plpgsql, vector
SELECT CASE WHEN (SELECT sum(amount) FROM orders) = 27532426.91
            THEN 'OK: your environment is ready'
            ELSE 'PROBLEM: wrong data, reset with: docker compose down -v && docker compose up -d --wait'
       END AS result;
SELECT now() AS checked_at, current_user;
