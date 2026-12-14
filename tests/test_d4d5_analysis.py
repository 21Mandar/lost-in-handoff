"""The D4/D5 pilot analysis (scripts/analyze_d4d5.py) on the committed pilot records."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("analyze_d4d5", ROOT / "scripts" / "analyze_d4d5.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


@pytest.mark.skipif(not A.SETS["pilot"].exists(), reason="pilot runs not present")
def test_pilot_d4_numbers():
    text = A.analyse()
    assert "Of 49 pilot D4 runs, 1 made a provenance" in text
    assert "| traced (lookup of the source; D4's own signal) | 0/39 | 0/39 |" in text
    assert "| check | 10 | 0/10 | 0 | 4/10 | 8/10 |" in text
    assert "| pilot | F2-D4 | 2 | executor | {\"call_id\": 10} |" in text
