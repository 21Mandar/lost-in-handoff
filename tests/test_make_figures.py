"""Offline checks for make_figures.py (tables and figures from summary.csv and comparisons.csv)."""

import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
import make_figures as MF  # noqa: E402

FP4 = Path(__file__).resolve().parents[1] / "runs" / "delta" / "fp4"


def test_paper_order():
    conds = ["S-F2-D0", "F4-D1", "clean-D3", "single-clean", "F1-D0", "clean-D0", "S-clean-D0"]
    assert sorted(conds, key=MF.sort_key) == [
        "single-clean", "clean-D0", "clean-D3", "F1-D0", "F4-D1", "S-clean-D0", "S-F2-D0"]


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
