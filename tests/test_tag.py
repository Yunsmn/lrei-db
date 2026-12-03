import json
import os
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

from t11.data import COUNTRIES
from t11.tag import INTERFACE_VERSION, TagCipher, truncate_bits

VECTOR = json.loads((Path(__file__).parent / "vectors" / "tag_v1.json").read_text())
MASTER = bytes.fromhex(VECTOR["master_key_hex"])


def test_matches_frozen_test_vector():
    """Other modules (attack, benchmark) rely on these exact tags: never change silently."""
    assert VECTOR["interface_version"] == INTERFACE_VERSION
    for bits, tags in VECTOR["tags"].items():
        cipher = TagCipher(MASTER, int(bits))
        assert {v: cipher.tag(v).hex() for v in tags} == tags


@pytest.mark.parametrize("bits", [1, 3, 7, 8, 9, 12, 16, 31, 32])
def test_tag_length_and_range(bits):
    tag = TagCipher(MASTER, bits).tag("MA")
    assert len(tag) == (bits + 7) // 8
    assert int.from_bytes(tag, "big") < 2**bits


def test_shorter_tag_is_a_prefix_of_longer_tag():
    """Tags of b bits are the first b bits of the same HMAC, whatever b is."""
    long = TagCipher(MASTER, 16)
    for bits in (1, 2, 5, 8, 11):
        short = TagCipher(MASTER, bits)
        for v in COUNTRIES:
            assert int.from_bytes(short.tag(v), "big") == int.from_bytes(long.tag(v), "big") >> (
                16 - bits
            )


def test_truncate_bits_non_byte_aligned():
    assert truncate_bits(b"\xff\xff", 3) == b"\x07"
    assert truncate_bits(b"\xab\xcd", 12) == b"\x0a\xbc"
    with pytest.raises(ValueError):
        truncate_bits(b"\x00" * 4, 0)
    with pytest.raises(ValueError):
        truncate_bits(b"\x00" * 4, 33)


def test_roundtrip_random_ciphertext_and_stable_tag():
    cipher = TagCipher(MASTER, 4)
    (ct1, tag1), (ct2, tag2) = cipher.encrypt("FR"), cipher.encrypt("FR")
    assert ct1 != ct2, "ciphertext column must stay randomized"
    assert tag1 == tag2 == cipher.tag("FR")
    assert cipher.decrypt(ct1) == cipher.decrypt(ct2) == "FR"
    assert cipher.search_tokens("FR") == [tag1]


def test_small_tags_collide_and_hide_values():
    """With 2^b < distinct values, several values must share a tag (pigeonhole)."""
    tags = {TagCipher(MASTER, 2).tag(v) for v in COUNTRIES}
    assert len(tags) <= 4 < len(COUNTRIES)


def test_tampered_ciphertext_rejected():
    cipher = TagCipher(MASTER, 8)
    ct, _ = cipher.encrypt("US")
    tampered = bytearray(ct)
    tampered[-1] ^= 1
    with pytest.raises(InvalidTag):
        cipher.decrypt(bytes(tampered))


def test_different_master_keys_give_unrelated_tags():
    a, b = TagCipher(MASTER, 16), TagCipher(os.urandom(96), 16)
    assert [a.tag(v) for v in COUNTRIES] != [b.tag(v) for v in COUNTRIES]
