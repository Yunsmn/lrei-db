import csv
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "results/01_frequency_attack.csv"
PADDED = ROOT / "results/05_padded_tag.csv"
SUMMARY = ROOT / "results/03_recovery_summary.csv"
summarize = runpy.run_path(str(ROOT / "experiments/03_summarize_recorded_results.py"))["summarize"]


def test_recorded_summary_matches_sources():
    records = summarize(BASELINE, PADDED)
    with SUMMARY.open(encoding="utf-8", newline="") as stream:
        assert list(csv.DictReader(stream)) == [
            {key: str(value) for key, value in row.items()} for row in records
        ]
    assert len(records) == 81
    baseline = [row for row in records if row["method"] == "reported"]
    assert len(baseline) == 4
    assert all(row["runs"] == 5 for row in baseline)
    assert all(row["runs"] == 10 for row in records if row not in baseline)
    rewrite = {
        row["method"]: row
        for row in records
        if row["scheme"] == "pad_rewrite" and row["tag_bits"] == "2"
    }
    assert rewrite["strongest_reported"]["mean_rows_recovered_pct"] == "10.66"
    assert rewrite["strongest_reported"]["max_rows_recovered_pct"] == "44.22"
    assert rewrite["tradeoff_score"]["mean_rows_recovered_pct"] == "29.53"
    assert rewrite["tradeoff_score"]["mean_chance_pct"] == "27.88"
    assert rewrite["A1"]["mean_values_recovered_pct"] == ""

    det_insert = {
        row["method"]: row for row in records if row["experiment"] == "07_det_insert_attack"
    }
    assert set(det_insert) == {"A1", "A3_count"}
    assert det_insert["A1"]["mean_rows_recovered_pct"] == "87.24"
    assert det_insert["A1"]["min_rows_recovered_pct"] == "80.81"
    assert det_insert["A1"]["max_rows_recovered_pct"] == "93.80"
    assert det_insert["A1"]["mean_values_recovered_pct"] == ""
    assert det_insert["A3_count"]["mean_rows_recovered_pct"] == "100.00"
    assert det_insert["A3_count"]["min_rows_recovered_pct"] == "100.00"
    assert det_insert["A3_count"]["mean_values_recovered_pct"] == "100.00"


def test_baseline_tied_scores_and_value_recovery():
    records = summarize(BASELINE, PADDED)
    uniform = next(
        row
        for row in records
        if row["dataset"] == "adm_lab uniform k=5" and row["scheme"] == "deterministic"
    )
    skewed = next(
        row
        for row in records
        if row["dataset"] == "zipf s=1 k=20" and row["scheme"] == "deterministic"
    )
    assert uniform["mean_rows_recovered_pct"] == uniform["median_rows_recovered_pct"] == "20.78"
    assert uniform["min_rows_recovered_pct"] == uniform["max_rows_recovered_pct"] == "20.78"
    assert skewed["mean_rows_recovered_pct"] == "92.24"
    assert skewed["mean_values_recovered_pct"] == "75.00"


def test_empty_and_incomplete_sources(tmp_path):
    empty = tmp_path / "empty.csv"
    empty.write_text("experiment,run\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no measurements"):
        summarize(empty, PADDED)
    incomplete = tmp_path / "incomplete.csv"
    incomplete.write_text("experiment,run\n01_frequency_attack,1\n", encoding="utf-8")
    with pytest.raises(KeyError):
        summarize(incomplete, PADDED)
