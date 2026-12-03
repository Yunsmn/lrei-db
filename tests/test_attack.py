import os
from collections import Counter

import pytest

from t11.attack import frequency_attack, guess_rows
from t11.crypto import ciphers_from_master
from t11.data import sample, uniform_pmf, zipf_pmf


def test_zipf_pmf_is_a_decreasing_distribution():
    pmf = zipf_pmf(20, 1.0)
    probs = list(pmf.values())
    assert sum(probs) == pytest.approx(1.0)
    assert probs == sorted(probs, reverse=True)
    assert probs[0] / probs[1] == pytest.approx(2.0)  # 1/1 vs 1/2


def test_sample_is_reproducible():
    pmf = zipf_pmf(5, 1.0)
    assert sample(pmf, 100, seed=1) == sample(pmf, 100, seed=1)
    assert sample(pmf, 100, seed=1) != sample(pmf, 100, seed=2)


def test_attack_breaks_deterministic_encryption_on_skewed_data():
    """Well-separated frequencies: every ciphertext is matched to its plaintext."""
    _, det = ciphers_from_master(os.urandom(96))
    aux = {"MA": 0.6, "FR": 0.3, "ES": 0.1}
    truth = ["MA"] * 600 + ["FR"] * 300 + ["ES"] * 100
    cts = [det.encrypt(v) for v in truth]
    mapping = frequency_attack(Counter(cts), aux)
    assert guess_rows(cts, mapping, aux) == truth


def test_attack_on_random_encryption_falls_back_to_most_likely_value():
    rnd, _ = ciphers_from_master(os.urandom(96))
    aux = {"MA": 0.6, "FR": 0.4}
    truth = ["MA"] * 6 + ["FR"] * 4
    cts = [rnd.encrypt(v) for v in truth]
    mapping = frequency_attack({}, aux)  # pg_stats has no MCV list for an all-distinct column
    assert mapping == {}
    assert guess_rows(cts, mapping, aux) == ["MA"] * 10  # = chance level, 60%


def test_attack_interface_types():
    mapping = frequency_attack({b"x": 3, b"y": 1}, uniform_pmf(("A", "B", "C")))
    assert set(mapping) == {b"x", b"y"}
    assert all(isinstance(v, str) for v in mapping.values())
