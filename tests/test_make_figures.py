"""Offline checks for make_figures.py (tables and figures from summary.csv and comparisons.csv)."""

import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
import make_figures as MF  # noqa: E402

FP4 = Path(__file__).resolve().parents[1] / "runs" / "delta" / "fp4"


def test_paper_order():
    conds = ["S-F2-D0", "F4-D1", "clean-D3", "single-clean", "F1-D0", "clean-D0", "S-clean-D0", "F2-D2R",
             "F2-D3", "F2-D2"]
    assert sorted(conds, key=MF.sort_key) == [
        "single-clean", "clean-D0", "clean-D3", "F1-D0", "F2-D2", "F2-D2R", "F2-D3", "F4-D1",
        "S-clean-D0", "S-F2-D0"]


def _summary_row(cond, **extra):
    row = {"condition": cond, "no_target": "0", "fault_fired": "30/30", "passed_on": "10/20",
           "wrong_value_write": "5/30", "fault_induced_failure": "4/10", "detected": "8/30"}
    return {**row, **extra}


def test_propagation_adds_fp4_columns_only_when_present(tmp_path):
    MF.table_propagation(tmp_path, "m", {"F2-D2": _summary_row("F2-D2")})
    plain = (tmp_path / "propagation.md").read_text()
    assert "Recovered" not in plain and "Caught by source check" not in plain
    MF.table_propagation(tmp_path, "m", {"F2-D2": _summary_row("F2-D2", recovered="3/8"),
                                         "S-F4-D0": _summary_row("S-F4-D0", caught_by_source_check="12/18")})
    md = (tmp_path / "propagation.md").read_text()
    assert "| Recovered | Caught by source check |" in md and "Supported citations" not in md
    assert "| F2-D2 | 0 | 30/30 (100%) | 10/20 (50%) | 5/30 (17%) | 4/10 (40%) | 8/30 (27%) | 3/8 (38%) | – |" in md


def test_ratio_and_frac():
    assert MF.ratio("15/20") == (15, 20)
    assert MF.ratio("-") is None and MF.ratio("") is None
    assert MF.frac("15/20") == "15/20 (75%)"
    assert MF.frac("0/0") == "–" and MF.frac("-") == "–"


def test_write_table_escapes_latex(tmp_path):
    MF.write_table(tmp_path, "t", "Rate 50% & more", ["A_b", "C"], [["x − y", "–"]], "lr",
                   [[False, True]])
    tex = (tmp_path / "t.tex").read_text()
    assert r"Rate 50\% \& more" in tex and r"A\_b" in tex and r"x $-$ y" in tex
    assert r"\textbf{--}" in tex and r"\label{tab:t}" in tex
    md = (tmp_path / "t.md").read_text()
    assert "| x − y | **–** |" in md


@pytest.mark.skipif(not (FP4 / "comparisons.csv").exists(), reason="FP4 runs not present")
def test_builds_every_table_and_figure_from_the_fp4_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["make_figures.py", str(FP4 / "qwen3-8b"), str(FP4 / "qwen3-14b"),
                                      "--out", str(tmp_path)])
    MF.main()
    tables = {p.name for p in (tmp_path / "tables").iterdir()}
    figures = {p.name for p in (tmp_path / "figures").iterdir()}
    assert tables == {f"{n}.{e}" for n in ("success", "propagation", "comparisons", "cost") for e in ("md", "tex")}
    assert figures == {f"{n}.{e}" for n in ("success_grid", "paired_effects", "model_compare")
                       for e in ("pdf", "png")}
    assert "| clean-D0 | 12/30 (40%) [25, 58] | 20/30 (67%) [49, 81] |" in \
        (tmp_path / "tables" / "success.md").read_text()
