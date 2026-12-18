import pytest

from t11.data import sample, sample_datasets, zipf_pmf

SETTINGS = {"k": 5, "skew": 1.0, "rows": 100, "seed": 42, "runs": 3}


def test_repeatable_separate_samples():
    datasets = list(sample_datasets(**SETTINGS))
    assert datasets == list(sample_datasets(**SETTINGS))
    assert [seed for seed, _ in datasets] == [42, 43, 44]
    assert len({tuple(values) for _, values in datasets}) == 3
    pmf = zipf_pmf(5, 1.0)
    for seed, values in datasets:
        assert len(values) == 100
        assert values == sample(pmf, 100, seed)


def test_zero_skew_samples_uniform_distribution():
    [(seed, values)] = sample_datasets(**(SETTINGS | {"skew": 0.0, "runs": 1}))
    assert values == sample(dict.fromkeys(("MA", "FR", "ES", "US", "DE"), 0.2), 100, seed)


def test_large_finite_skew_stays_sampleable():
    [(_, values)] = sample_datasets(**(SETTINGS | {"skew": 10_000.0, "runs": 1}))
    assert values == ["MA"] * 100


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"k": 0}, "k must be in"),
        ({"rows": 0}, "rows must be positive"),
        ({"runs": 0}, "runs must be positive"),
        ({"seed": -1}, "seed must be nonnegative"),
        ({"skew": -1.0}, "skew must be finite and nonnegative"),
        ({"skew": float("nan")}, "skew must be finite and nonnegative"),
    ],
)
def test_invalid_sample_settings(overrides, message):
    with pytest.raises(ValueError, match=message):
        list(sample_datasets(**(SETTINGS | overrides)))
