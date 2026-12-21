"""The guided demo must show both padded-insert paths with a fresh key."""

import pytest

from t11 import demo
from t11.data import sample, zipf_pmf
from t11.demo_guided import second_insert_value
from t11.tag import TagCipher
from t11.tag_pad import group_tags, plan


@pytest.mark.parametrize("key_byte", range(10))
def test_second_known_insert_takes_the_other_padding_path(key_byte):
    truth = sample(zipf_pmf(demo.K, 1.0), demo.ROWS, seed=demo.SEED)
    cipher = TagCipher(bytes([key_byte]) * 96, demo.TAG_BITS[0])
    decoys = plan(truth, cipher)
    other = second_insert_value(cipher, decoys)

    assert other != "MA"
    ma_tag = cipher.tag("MA")
    other_tag = cipher.tag(other)
    if decoys[ma_tag]:
        # MA replaces a decoy, leaving a zero-decoy group for the second insert.
        assert decoys[other_tag] == 0
    else:
        # MA grows every group, adding a decoy to any other group.
        assert other_tag != ma_tag


def test_second_insert_when_all_groups_start_full():
    cipher = TagCipher(bytes(96), demo.TAG_BITS[0])
    decoys = dict.fromkeys(group_tags(demo.TAG_BITS[0]), 0)
    other = second_insert_value(cipher, decoys)
    assert cipher.tag(other) != cipher.tag("MA")
