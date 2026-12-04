from __future__ import annotations

from collections import Counter
import html
from pathlib import Path

from .common import write_json, write_text


EXPECTED_REWARDS = {"nop": 0.0, "oracle": 1.0}

NAMES = {
    "G01": "Baseline integrity",
    "G02": "Feature novelty",
    "G03": "Requirement coverage",
    "G04": "Baseline reward",
    "G05": "Reference reward",
    "G06": "Regression protection",
    "G07": "Mutation resistance",
    "G08": "Repeatability",
    "G09": "Agent environment",
    "G10": "Task diversity",
    "G11": "Environment stability",
    "G12": "Provenance",
}


def gate(gates: dict, key: str, ok: bool, detail: object) -> None:
    gates[key] = {"name": NAMES[key], "passed": ok, "detail": detail}


def acceptable(gates: dict) -> bool:
    return all(gates.get(key, {}).get("passed") is True for key in NAMES)


def mutation_score(outcomes: list[dict]) -> dict:
    totals = dict(Counter(item["status"] for item in outcomes))
    killed = totals.get("killed", 0)
    detectable = killed + totals.get("survived", 0)
    return {"counts": totals, "eligible": detectable,
            "score": killed / detectable if detectable else None}


def _regression_ok(result: dict) -> bool:
    evaluation = result.get("evaluation") or {}
    return (evaluation.get("regression") or {}).get("ok") is True


def harbor_gates(gates: dict, trials: list[dict], repetitions: int, feature_count: int) -> None:
    nop = [result for result in trials if result["agent"] == "nop"]
    oracle = [result for result in trials if result["agent"] == "oracle"]
    nop_first = nop[0] if nop else {}
    oracle_first = oracle[0] if oracle else {}
    first_feature = (nop_first.get("evaluation") or {}).get("feature", {})
    gate(gates, "G04", nop_first.get("reward") == EXPECTED_REWARDS["nop"] and _regression_ok(nop_first)
         and first_feature.get("failed") == feature_count, nop_first)
    gate(gates, "G05", oracle_first.get("reward") == EXPECTED_REWARDS["oracle"], oracle_first)
    gate(gates, "G06", len(trials) == 2 * repetitions and all(map(_regression_ok, trials)),
         {"successful_suites": sum(map(_regression_ok, trials)), "required_suites": 2 * repetitions})
    expected_repeats = set(range(1, repetitions + 1))
    repeatable = len(trials) == 2 * repetitions and len(nop) == len(oracle) == repetitions
    for agent, results in (("nop", nop), ("oracle", oracle)):
        repeats = {result.get("repeat") for result in results}
        repeatable = repeatable and repeats == expected_repeats and all(
            result.get("reward") == EXPECTED_REWARDS[agent] and _regression_ok(result)
            and result.get("evaluation") == results[0].get("evaluation")
            for result in results
        )
    gate(gates, "G08", repeatable,
         {"required_per_agent": repetitions,
          "nop": [result.get("reward") for result in nop],
          "oracle": [result.get("reward") for result in oracle]})


def save_report(evidence: Path, summary: dict) -> None:
    write_json(evidence / "summary.json", summary)
    rows = []
    for task in summary.get("tasks", []):
        gates = task["gates"]
        mutations = (gates.get("G07") or {}).get("detail") or {}
        score = mutations.get("score") if isinstance(mutations, dict) else None
        details = [
            f'<li class="{"ok" if item["passed"] else "failed"}">{html.escape(code)} '
            f'{html.escape(item["name"])} &nbsp; {"Pass" if item["passed"] else "Fail"}</li>'
            for code, item in sorted(gates.items())
        ]
        rows.append(
            "<tr><td><details><summary>" + html.escape(task["id"]) + "</summary><ul>"
            + "".join(details) + "</ul></details></td><td>" + html.escape(task["status"])
            + "</td><td>" + html.escape(str((gates.get("G04", {}).get("detail") or {}).get("reward", "—")))
            + "</td><td>" + html.escape(str((gates.get("G05", {}).get("detail") or {}).get("reward", "—")))
            + "</td><td>" + (f"{score:.1%}" if score is not None else "—") + "</td></tr>"
        )
    error = f"<p>{html.escape(summary['failure'])}</p>" if summary.get("failure") else ""
    baseline = summary.get("baseline_counts") or {}
    passed = baseline.get("passed", "—")
    doc = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VeritasForge validation</title>
<style>
body{{font:16px system-ui;background:#0d1627;color:#edf4ff;max-width:1000px;margin:5rem auto;padding:0 1.5rem}}
h1{{font-size:3rem;margin-bottom:.4rem}} p,small{{color:#b6c7df}}
table{{width:100%;border-collapse:collapse;background:#172439;margin-top:2rem}}
th,td{{padding:1rem;text-align:left;border-bottom:1px solid #33445c;vertical-align:top}}
ul{{padding-left:1.3rem}} summary{{cursor:pointer}} .ok{{color:#86e5b3}} .failed{{color:#ffabab}}
a{{color:#a3d2ff}} code{{overflow-wrap:anywhere}}
</style>
<h1>VeritasForge validation</h1>
<p>{html.escape(summary['repository'])} &nbsp; <code>{html.escape(summary['commit'])}</code></p>
<p>{summary.get('accepted', 0)} of {summary['requested']} tasks accepted · {passed} upstream tests passed</p>
{error}
<table><thead><tr><th>Task and quality gates</th><th>Status</th><th>NOP</th><th>Oracle</th><th>Mutation</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p><a href="summary.json">Download the machine-readable results</a></p>
</html>
"""
    write_text(evidence / "report.html", doc)
