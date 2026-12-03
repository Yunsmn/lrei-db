-- LREI-DB defense, TAG_b: random ciphertext plus a short keyed tag that the index can use.
-- Runs after 02_t11_schema.sql on the first start of an empty volume.
-- Created EMPTY: encryption and tagging happen client-side. Fill with:  make load
-- (tag size: t11.tag.DEFAULT_BITS; experiments create their own tag tables).
CREATE TABLE t11.customers_tag (
  id          int   PRIMARY KEY,
  name        text  NOT NULL,
  country_ct  bytea NOT NULL,   -- AES-256-GCM, fresh nonce: leaks nothing by itself
  country_tag bytea NOT NULL    -- first b bits of HMAC-SHA256(k_tag, country)
);
CREATE INDEX customers_tag_country_tag_idx ON t11.customers_tag (country_tag);
