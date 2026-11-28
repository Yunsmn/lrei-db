-- adm_lab: reproducible baseline = state expected at the start of Chapter 7
-- (Lab 1 schema + data, orders grown to ~500k as in Lab 3, no secondary indexes).
-- Runs automatically on the first start of an empty volume.

CREATE EXTENSION IF NOT EXISTS pageinspect;      -- Ch3: B-tree internals
CREATE EXTENSION IF NOT EXISTS pg_buffercache;   -- Ch6: buffer pool
CREATE EXTENSION IF NOT EXISTS vector;           -- Ch13: pgvector

CREATE TABLE customers (
  id         serial PRIMARY KEY,
  name       text    NOT NULL,
  country    char(2) NOT NULL,
  created_at date    NOT NULL DEFAULT current_date
);

CREATE TABLE products (
  id    serial PRIMARY KEY,
  title text   NOT NULL,
  price numeric(8,2) NOT NULL
);

CREATE TABLE orders (
  id         serial PRIMARY KEY,
  cust_id    int NOT NULL REFERENCES customers(id),
  product_id int NOT NULL REFERENCES products(id),
  amount     numeric(8,2) NOT NULL,
  order_date date NOT NULL
);

SELECT setseed(0.42);

-- 10,000 customers across 5 countries (Lab 1)
INSERT INTO customers (name, country)
SELECT 'Customer ' || g,
       (ARRAY['MA','FR','ES','US','DE'])[1 + floor(random()*5)::int]
FROM generate_series(1,10000) g;

-- 200 products (Lab 1)
INSERT INTO products (title, price)
SELECT 'Product ' || g, round((random()*100 + 5)::numeric, 2)
FROM generate_series(1,200) g;

-- 500,000 orders (Lab 1: 50k, Lab 3: +450k)
INSERT INTO orders (cust_id, product_id, amount, order_date)
SELECT 1 + floor(random()*10000)::int,
       1 + floor(random()*200)::int,
       round((random()*100 + 5)::numeric, 2),
       date '2025-01-01' + (floor(random()*365)::int)
FROM generate_series(1,500000) g;

VACUUM ANALYZE;
