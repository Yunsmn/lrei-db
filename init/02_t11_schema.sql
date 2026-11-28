-- T11: Indexes on encrypted columns.
-- Runs automatically after 01_adm_lab.sql on the first start of an empty volume.
-- Tables are created EMPTY here: encryption happens client-side (CryptDB model),
-- so the server never sees the key. Fill them with:  make load
CREATE SCHEMA IF NOT EXISTS t11;

-- Random (probabilistic) encryption: AES-GCM with a fresh nonce per row.
-- Equal plaintexts give different ciphertexts -> an index on country_ct is useless.
CREATE TABLE t11.customers_rnd (
  id         int PRIMARY KEY,
  name       text    NOT NULL,
  country_ct bytea   NOT NULL
);

-- Deterministic encryption: AES-SIV, same plaintext -> same ciphertext.
-- Equality search and a B-tree index work, but equal values are visible as equal.
CREATE TABLE t11.customers_det (
  id         int PRIMARY KEY,
  name       text    NOT NULL,
  country_ct bytea   NOT NULL
);
CREATE INDEX customers_det_country_ct_idx ON t11.customers_det (country_ct);
