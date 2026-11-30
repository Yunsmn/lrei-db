"""Frequency analysis (Naveed, Kamara, Wright, CCS 2015, section on frequency analysis).

The attacker has no key. It sees ciphertext counts (here read from PostgreSQL's own planner
statistics, pg_stats, so it does not even scan the table) and knows the public distribution of
the attribute (aux). It matches the i-th most frequent ciphertext to the i-th most likely value.

Shared interface (teammates.md): attack(counts, aux) -> {ciphertext: guessed plaintext}.
"""

import psycopg


def frequency_attack(counts: dict[bytes, int], aux: dict[str, float]) -> dict[bytes, str]:
    """Rank-match ciphertexts to plaintexts. Ties are broken by ciphertext bytes (arbitrary)."""
    cts = sorted(counts, key=lambda ct: (-counts[ct], ct))
    values = sorted(aux, key=lambda v: (-aux[v], v))
    return dict(zip(cts, values, strict=False))


def counts_from_pg_stats(conn: psycopg.Connection, table: str, column: str) -> dict[bytes, int]:
    """Ciphertext histogram as PostgreSQL publishes it after ANALYZE (no table scan).

    most_common_freqs * reltuples gives the counts. A randomly encrypted column has no
    repeated value, so pg_stats has no MCV list and the attacker gets an empty histogram.
    """
    schema, name = table.split(".")
    row = conn.execute(
        "SELECT s.most_common_vals::text::bytea[], s.most_common_freqs, c.reltuples "
        "FROM pg_stats s JOIN pg_namespace n ON n.nspname = s.schemaname "
        "JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = s.tablename "
        "WHERE s.schemaname = %s AND s.tablename = %s AND s.attname = %s",
        (schema, name, column),
    ).fetchone()
    if row is None:
        raise LookupError(f"no pg_stats for {table}.{column}: run ANALYZE first")
    vals, freqs, reltuples = row
    if not vals:
        return {}
    return {bytes(v): round(f * reltuples) for v, f in zip(vals, freqs, strict=True)}


def guess_rows(cts: list[bytes], mapping: dict[bytes, str], aux: dict[str, float]) -> list[str]:
    """Guess per row; a ciphertext the attack could not map gets the most likely value."""
    fallback = max(aux, key=aux.get)
    return [mapping.get(ct, fallback) for ct in cts]
