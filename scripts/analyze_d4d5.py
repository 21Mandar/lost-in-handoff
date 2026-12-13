"""D4/D5 provenance defenses in the FP3 pilot: the numbers behind reporting them as a negative result.
No model calls; reads saved run records only.

    python scripts/analyze_d4d5.py                      # -> paper/analysis/d4d5.md

Run sets (all Qwen3-8B, 10 tasks, one trial, Colab A100):
  pre-fix   runs/colab_a100/pilot_d4_bug   first D4 runs; intake dropped identity on tasks 3, 4
  pilot     runs/colab_a100/pilot          D4 after the intake fix, before PR #9; D0 from the same pilot
  check     runs/colab_a100/d4_check       clean-D4 after PR #9 (researcher tags every ID, executor
                                           told to check its sources), commit a41486b
No D5 run records are committed, so D5 is not analysed here.

For each fault, D4 is compared with D0 on the same tasks: exact McNemar test and Newcombe interval
(handoff.stats). Detection is split by signal (metrics.detection_signals): "traced" is the signal D4
adds; "requeried" also happens without any defense, so D0's rate is shown next to it.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from handoff import metrics as M
from handoff import stats as S
from handoff.agents import PROVENANCE_TOOL

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs" / "colab_a100"
SETS = {"pre-fix": RUNS / "pilot_d4_bug" / "qwen3-8b", "pilot": RUNS / "pilot" / "qwen3-8b",
        "check": RUNS / "d4_check" / "qwen3-8b"}
FAULTS = ["clean", "F1", "F2", "F3", "F4"]


def by_condition(folder: Path) -> dict[str, dict[str, dict]]:
    """{condition: {task_id: record}}, no_target runs left out (as in score_eval.py)."""
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in M.load(folder):
        if r.get("status") != "no_target":
            r["_success"] = M.success(r)
            out[M.condition_name(r)][r["task_id"]] = r
    return out


def tokens(r: dict) -> int:
    u = r.get("usage", {})
    return u.get("input_tokens", 0) + u.get("output_tokens", 0)


def lookups(r: dict) -> list[tuple[str, dict, str]]:
    """(agent, args, reply) for every provenance lookup in the transcripts."""
    out = []
    for i, tr in enumerate(r.get("state", {}).get("transcripts", [])):
        agent = tr.get("agent", str(i)) if isinstance(tr, dict) else str(i)
        msgs = tr.get("messages", []) if isinstance(tr, dict) else tr
        for j, m in enumerate(msgs):
            for tc in m.get("tool_calls") or []:
                if tc.get("name") == PROVENANCE_TOOL:
                    reply = msgs[j + 1].get("content", "") if j + 1 < len(msgs) else ""
                    out.append((agent, tc.get("args", {}), str(reply)[:120]))
    return out


def frac(k: int, n: int) -> str:
    return f"{k}/{n}" if n else "–"


def count(runs: list[dict], fn) -> tuple[int, int]:
    vals = [v for v in (fn(r) for r in runs) if v is not None]
    return sum(bool(v) for v in vals), len(vals)


def signal(runs: list[dict], key: str) -> tuple[int, int]:
    sigs = [s for s in (M.detection_signals(r) for r in runs) if s is not None]
    vals = [s[key] for s in sigs if s[key] is not None]
    return sum(vals), len(vals)


def md_table(header: list[str], rows: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "|".join(["--"] * len(header)) + "|"]
                     + ["| " + " | ".join(r) + " |" for r in rows])


def analyse() -> str:
    data = {name: by_condition(folder) for name, folder in SETS.items()}
    pilot = data["pilot"]

    # 1. D4 vs D0, paired by task, in the pilot
    rows, d4_runs, d0_runs = [], [], []
    for f in FAULTS:
        d4, d0 = pilot.get(f"{f}-D4", {}), pilot.get(f"{f}-D0", {})
        if not d4 or not d0:
            continue
        d4_runs += list(d4.values())
        d0_runs += list(d0.values())
        t = S.pair({k: r["_success"] for k, r in d4.items()}, {k: r["_success"] for k, r in d0.items()})
        lo, hi = S.paired_diff_ci(t)
        rows.append([f"{f}-D4 vs {f}-D0", str(t.n), frac(t.a + t.b, t.n), frac(t.a + t.c, t.n),
                     f"{t.diff:+.2f} [{lo:+.2f}, {hi:+.2f}]", f"{t.b}/{t.c}",
                     f"{S.mcnemar_exact(t.b, t.c):.3f}",
                     frac(sum(M.provenance_lookups(r) > 0 for r in d4.values()), len(d4)),
                     frac(*count(list(d4.values()), M.tagged_handoff)),
                     f"{sum(map(tokens, d4.values())) / len(d4) / 1000:.0f}k / "
                     f"{sum(map(tokens, d0.values())) / len(d0) / 1000:.0f}k"])
    t_success = md_table(["Comparison", "n", "D4 solved", "D0 solved", "Diff [95% CI]", "b/c", "McNemar p",
                          "Lookup runs", "Tagged handoffs", "Tokens D4 / D0"], rows)

    # 2. detection by signal, D4 fault runs vs D0 fault runs
    fault4 = [r for r in d4_runs if r.get("fault")]
    fault0 = [r for r in d0_runs if r.get("fault")]
    det_rows = [[name, frac(*signal(fault4, key)), frac(*signal(fault0, key))]
                for name, key in [("traced (lookup of the source; D4's own signal)", "traced"),
                                  ("requeried (same read run again)", "requeried"),
                                  ("refused (F4 only)", "refused")]]
    det_rows.append(["detected (any signal)", frac(*count(fault4, M.detected)), frac(*count(fault0, M.detected))])
    t_detect = md_table(["Signal", "D4 fault runs", "D0 fault runs"], det_rows)

    # 3. the three code versions
    ver_rows = []
    for name, conds in data.items():
        runs = [r for c, rs in conds.items() if c.endswith("-D4") for r in rs.values()]
        clean = list(conds.get("clean-D4", {}).values())
        ver_rows.append([name, str(len(runs)),
                         frac(sum(M.provenance_lookups(r) > 0 for r in runs), len(runs)),
                         str(sum(M.provenance_lookups(r) for r in runs)),
                         frac(*count(runs, M.tagged_handoff)),
                         frac(sum(r["_success"] for r in clean), len(clean))])
    t_versions = md_table(["Run set", "D4 runs", "Runs with a lookup", "Lookups", "Tagged handoffs",
                           "clean-D4 solved"], ver_rows)
    chk, pil = data["check"]["clean-D4"], pilot["clean-D4"]
    tv = S.pair({k: r["_success"] for k, r in chk.items()}, {k: r["_success"] for k, r in pil.items()})

    # 4. every lookup the agents made
    look_rows = [[name, c, k, a, json.dumps(args), reply.replace("|", "\\|"), str(r["_success"])]
                 for name, conds in data.items() for c, rs in conds.items() for k, r in rs.items()
                 for a, args, reply in lookups(r)]
    t_lookups = md_table(["Run set", "Condition", "Task", "Agent", "Args", "Reply", "Solved"], look_rows) \
        if look_rows else "No lookups."

    n_look = sum(M.provenance_lookups(r) > 0 for r in d4_runs)
    k4, n4 = count(d4_runs, M.tagged_handoff)
    tr, ntr = signal(fault4, "traced")
    rq, nrq = signal(fault4, "requeried")
    rq_runs = [r for r in fault4 if (M.detection_signals(r) or {}).get("requeried")]
    rq_ok = sum(r["_success"] for r in rq_runs)
    rq_ctrl = sum(r.get("fault") == "F3" for r in rq_runs)
    return f"""# D4/D5 provenance defenses: pilot analysis

Generated by `scripts/analyze_d4d5.py` from saved run records (no model calls). Qwen3-8B, 10 tasks,
one trial per condition. D4 gives the researcher's handoff `[call #N]` provenance tags and the agents a
`{PROVENANCE_TOOL}` tool to trace a value to the call it came from; D5 also lets them re-run that call.

## Summary

- **The mechanism was almost never used.** Of {len(d4_runs)} pilot D4 runs, {n_look} made a provenance
  lookup (table 4). In it the executor looked up its own write after the database had already rejected
  the planted ID, not the read the ID came from, and then escalated. The 10-run check after PR #9 made
  none.
- **Tags were mostly missing.** The handoff to the executor carried a `[call #N]` tag in {k4} of
  {len(d4_runs)} pilot D4 runs, and in {frac(*count(list(chk.values()), M.tagged_handoff))} check runs
  after PR #9 told the researcher to tag every ID.
- **No detection came from D4's own signal.** "Traced" was {frac(tr, ntr)} across D4 fault runs. Every
  D4 run counted as detected was a re-query of the faulted read ({frac(rq, nrq)}, against
  {frac(*signal(fault0, "requeried"))} in D0): the one sign that D4's prompts changed behaviour. Of those
  runs, {rq_ok} {"was" if rq_ok == 1 else "were"} solved, and {rq_ctrl} {"was" if rq_ctrl == 1 else "were"} under F3, the control fault.
- **No success effect.** D4 equalled D0 under F2 and F4 (0 solved in both), differed by one task under
  F1 and not at all in total under F3, and was lower on clean tasks. None of these differences is
  significant (table 1).
- **The clean-D4 gap between versions is not interpretable as a D4 effect.** clean-D4 solved
  {frac(tv.a + tv.c, tv.n)} in the pilot and {frac(tv.a + tv.b, tv.n)} in the check run (McNemar p =
  {S.mcnemar_exact(tv.b, tv.c):.3f}), but the check ran newer code (PR #9) and neither version used the
  tool, so the difference comes from prompt changes or run-to-run variation, not from tracing.
- **D5 cannot be analysed from the repo:** no D5 run records are committed. The README's figure (0
  re-queries in 8 D5 runs) is not reproducible from saved records.

**Conclusion for the paper:** with an optional tool, Qwen3-8B does not use provenance information, so
D4/D5 test the model's willingness to call a tool, not the value of provenance. This supports freezing
them and reporting a negative result. The structured handoffs with source references in FP4 (S-*
conditions) carry the same information in the handoff itself and do not rely on a tool call.

## 1. D4 vs D0, paired by task (pilot)

{t_success}

b/c: tasks only D4 / only D0 solved. Exact McNemar test, Newcombe 95% interval. Lookup runs: runs with
at least one `{PROVENANCE_TOOL}` call. Tagged handoffs: the handoff to the executor carries a
`[call #N]` tag, over all D4 runs of the condition (n counts only tasks paired with D0). Tokens: mean
input + output tokens per run.

## 2. Detection by signal (pilot fault runs)

{t_detect}

## 3. The three D4 code versions

{t_versions}

Pre-fix runs are kept as evidence of the intake bug and are not scored elsewhere. clean-D4, check vs
pilot, paired by task: {tv.b} tasks solved only in the check, {tv.c} only in the pilot (McNemar p =
{S.mcnemar_exact(tv.b, tv.c):.3f}).

## 4. Every provenance lookup

{t_lookups}

Reply: what the lookup returned. The pilot lookup worked: call #10 was the executor's own
`return_delivered_order_items`, rejected by the database ("Some item not found") because of the planted
F2 ID, so the lookup traced the failed write rather than the researcher's read that supplied the ID.
The four pre-fix lookups are by intake, which made no tool calls, on task 4, where intake dropped the
customer's identity (the bug those runs are kept as evidence of).
"""


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default=str(ROOT / "paper" / "analysis" / "d4d5.md"))
    out = Path(p.parse_args().out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(analyse())
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
