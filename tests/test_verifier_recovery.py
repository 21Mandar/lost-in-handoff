from types import SimpleNamespace

import pytest

from handoff.agents import RunConfig, Usage, _execute


@pytest.fixture
def propose_write(monkeypatch):
    env = SimpleNamespace(
        log=[
            SimpleNamespace(
                step=1, tool="get_order_details", args={},
                output="Correct value: blue", is_write=False,
            ),
            SimpleNamespace(
                step=2, tool="modify_order", args={},
                output="Prior write", is_write=True,
            ),
        ],
        is_write=lambda tool: tool == "modify_order",
    )
    usage = Usage()
    offers = {}

    def propose(reply, *, recovery=True, value="red"):
        monkeypatch.setattr(
            RunConfig, "llm",
            lambda self: SimpleNamespace(
                invoke=lambda messages: SimpleNamespace(content=reply),
            ),
        )
        config = RunConfig(verifier=True, verifier_recovery=recovery)
        feedback = _execute(
            "executor",
            {"name": "modify_order", "args": {"value": value}},
            ["modify_order"],
            env,
            config,
            usage,
            "Update the order.",
            recovery_offers_by_tool=offers,
        )
        return feedback, usage

    return propose


def test_d2r_returns_the_cited_read(propose_write):
    feedback, usage = propose_write("REJECT: value differs | EVIDENCE: call #1")
    assert "Evidence (call #1): Correct value: blue" in feedback
    assert usage.recovery_offers == 1
    assert usage.evidence_missing == 0


@pytest.mark.parametrize("suffix", [
    "",
    " | EVIDENCE: call #abc",
    " | EVIDENCE: call #99",
    " | EVIDENCE: call #2",
])
def test_d2r_falls_back_without_a_valid_read(propose_write, suffix):
    feedback, usage = propose_write(f"REJECT: value differs{suffix}")
    assert feedback == (
        "Blocked by verifier: value differs. "
        "Fix the action or explain why it cannot be done."
    )
    assert usage.recovery_offers == 0
    assert usage.evidence_missing == 1


def test_d2r_stops_offering_evidence_after_two_attempts(propose_write):
    reply = "REJECT: value differs | EVIDENCE: call #1"
    first, _ = propose_write(reply, value="red")
    second, _ = propose_write(reply, value="green")
    third, usage = propose_write(reply, value="yellow")

    assert "Evidence (call #1)" in first
    assert "Evidence (call #1)" in second
    assert "Evidence" not in third
    assert usage.recovery_offers == 2
    assert usage.evidence_missing == 0


def test_d2_keeps_its_original_block_message(propose_write):
    feedback, usage = propose_write("REJECT: value differs", recovery=False)
    assert feedback == (
        "Blocked by verifier: value differs. "
        "Fix the action or explain why it cannot be done."
    )
    assert usage.recovery_offers == 0
    assert usage.evidence_missing == 0