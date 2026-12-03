-- T11 smoke check:  make t11-check
-- What the server (= the attacker in our threat model) sees for each scheme.
\pset footer off
SELECT 'plaintext' AS scheme, count(*) AS rows, count(DISTINCT country) AS distinct_values FROM customers
UNION ALL
SELECT 'random',        count(*), count(DISTINCT country_ct) FROM t11.customers_rnd
UNION ALL
SELECT 'deterministic', count(*), count(DISTINCT country_ct) FROM t11.customers_det
UNION ALL
SELECT 'tag (ciphertext)', count(*), count(DISTINCT country_ct) FROM t11.customers_tag
UNION ALL
SELECT 'tag (tag column)', count(*), count(DISTINCT country_tag) FROM t11.customers_tag;

-- Ciphertext histogram for the deterministic column: the raw input of a frequency attack.
SELECT encode(substr(country_ct, 1, 8), 'hex') AS ct_prefix, count(*) AS n
FROM t11.customers_det GROUP BY country_ct ORDER BY n DESC;

-- The index is usable for equality on the deterministic column:
EXPLAIN (COSTS OFF)
SELECT id FROM t11.customers_det
WHERE country_ct = (SELECT country_ct FROM t11.customers_det LIMIT 1);
