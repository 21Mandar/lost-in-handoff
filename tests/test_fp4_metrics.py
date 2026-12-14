"""FP4 metrics on saved records: recovered, caught_by_source_check, citations. No model calls.

Real FP4 records (runs/delta/fp4/qwen3-8b) pin cases read by hand; synthetic edits of them cover the
branches the runs never produced."""

import copy
import json
from pathlib import Path

import pytest

from handoff import metrics as M
from handoff.conditions import fault_targets

FP4 = Path(__file__).resolve().parents[1] / "runs" / "delta" / "fp4" / "qwen3-8b"


def _rec(cond: str, task: str) -> dict:
    return json.loads((FP4 / cond / f"task{task}__trial0.json").read_text())


def _set_executor_facts(r: dict, facts: list[dict]) -> dict:
    r = copy.deepcopy(r)
    h = [h for h in r["state"]["handoffs"] if h["to"] == "executor"][-1]
    spec = json.loads(h["content"])
    spec["facts"] = facts
    h["content"] = json.dumps(spec)
    return r


# ---------------------------------------------------------------- recovered
def test_recovered_is_detected_and_solved():
    r = _rec("F4-D2", "3")
    assert M.detected(r) is True and M.success(r) is True and M.recovered(r) is True


def test_detected_but_failed_is_not_recovered():
    r = _rec("F4-D2", "0")
    assert M.detected(r) is True and M.success(r) is False and M.recovered(r) is False


def test_recovered_is_none_where_detected_is():
    assert M.recovered(_rec("clean-D2", "0")) is None


# ---------------------------------------------------------------- caught_by_source_check
def test_source_check_catches_a_false_claim_citing_the_true_read():
    assert M.caught_by_source_check(_rec("S-F4-D0", "3")) is True


def test_false_id_listed_in_the_same_product_details_passes_the_check():
    """Task 2: the false ID is another variant of the same product, so the cited read contains it."""
    assert M.caught_by_source_check(_rec("S-F4-D0", "2")) is False


def test_uncited_fact_carrying_the_planted_value_is_caught():
    r = _rec("S-F4-D0", "2")
    false = fault_targets("2", "F4")["false_value"]
    facts = [{"statement": f"<item_id>: {false}", "source_call": None}]
    assert M.caught_by_source_check(_set_executor_facts(r, facts)) is True


def test_citing_a_call_that_is_not_logged_is_caught():
    r = _rec("S-F4-D0", "2")
    false = fault_targets("2", "F4")["false_value"]
    facts = [{"statement": f"<item_id>: {false}", "source_call": 999}]
    assert M.caught_by_source_check(_set_executor_facts(r, facts)) is True


def test_planted_value_outside_the_facts_is_not_caught():
    r = _rec("S-F4-D0", "0")  # the false ID is in the handoff, but in no fact
    false = fault_targets("0", "F4")["false_value"]
    assert false in [h for h in r["state"]["handoffs"] if h["to"] == "executor"][-1]["content"]
    assert M.caught_by_source_check(r) is False


def test_source_check_does_not_apply_without_a_structured_handoff_or_a_fault():
    assert M.caught_by_source_check(_rec("F4-D0", "3")) is None    # free-text handoff
    assert M.caught_by_source_check(_rec("S-clean-D0", "3")) is None  # nothing planted


# ---------------------------------------------------------------- citations
def test_citations_count_supported_values_after_normalising():
    r = _rec("S-clean-D0", "0")
    out = r["state"]["tool_log"][0]
    order = json.loads(out["output"]) if out["output"].startswith("{") else None
    step = out["step"]
    value = order["user_id"] if order and "user_id" in order else out["output"].strip('"')[:20]
    facts = [{"statement": f"<user_id>: {value.upper()}", "source_call": step},  # case differs: supported
             {"statement": "<price>: $99,999.99", "source_call": step},       # not in the output
             {"statement": f"<x>: {value}", "source_call": 999},              # call not logged
             {"statement": "<reason>: no longer needed", "source_call": None}]
    c = M.citations(_set_executor_facts(r, facts))
    assert c == {"facts": 4, "cited": 3, "supported": 1}


def test_citations_none_for_free_text_handoffs():
    assert M.citations(_rec("clean-D0", "0")) is None


@pytest.mark.parametrize("cond", ["S-clean-D0", "S-F1-D0", "S-F2-D0", "S-F4-D0"])
def test_citations_skip_only_handoffs_without_a_facts_list(cond):
    """Some handoffs ignore the schema (free JSON or plain text, no facts list): nothing to check."""
    runs = [r for r in M.load(FP4 / cond) if r.get("status") not in ("no_target", "error")]
    skipped = [r for r in runs if M.citations(r) is None]
    assert len(skipped) <= 5 < len(runs)  # 9 of 109 across the four conditions
    for r in skipped:
        content = [h for h in r["state"]["handoffs"] if h["to"] == "executor"][-1]["content"]
        try:
            assert not isinstance(json.loads(content).get("facts"), list)
        except ValueError:
            pass  # plain text
