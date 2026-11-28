import os

import pytest
from cryptography.exceptions import InvalidTag

from t11.crypto import ciphers_from_master

MASTER = os.urandom(96)


@pytest.fixture
def ciphers():
    return ciphers_from_master(MASTER)


def test_random_roundtrip_and_unlinkable(ciphers):
    rnd, _ = ciphers
    a, b = rnd.encrypt("MA"), rnd.encrypt("MA")
    assert a != b
    assert rnd.decrypt(a) == rnd.decrypt(b) == "MA"


def test_deterministic_roundtrip_and_equal(ciphers):
    _, det = ciphers
    assert det.encrypt("FR") == det.encrypt("FR")
    assert det.encrypt("FR") != det.encrypt("ES")
    assert det.decrypt(det.encrypt("FR")) == "FR"


def test_tampered_ciphertext_rejected(ciphers):
    rnd, det = ciphers
    for cipher in (rnd, det):
        blob = bytearray(cipher.encrypt("US"))
        blob[-1] ^= 1
        with pytest.raises(InvalidTag):
            cipher.decrypt(bytes(blob))
