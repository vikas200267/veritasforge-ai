"""Run the generated tests and verifier on the pinned checkout."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest


REPO = Path("/app")
TESTS = Path(__file__).resolve().parent


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class Observer:
    def __init__(self) -> None:
        self.selected: list[str] = []
        self.results: dict[str, str] = {}
        self.coverage: dict[str, list[str]] = defaultdict(list)

    def pytest_configure(self, config: pytest.Config) -> None:
        config.addinivalue_line("markers", "requirement(*ids): task requirements covered by a test")

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.selected = [item.nodeid for item in session.items]
        for item in session.items:
            for marker in item.iter_markers("requirement"):
                for identifier in marker.args:
                    self.coverage[identifier].append(item.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call":
            state = report.outcome
            if hasattr(report, "wasxfail"):
                state = "xfailed" if report.skipped else "xpassed"
            self.results[report.nodeid] = state
        elif report.failed:
            self.results[report.nodeid] = "error"
        elif report.skipped and report.when == "setup":
            self.results[report.nodeid] = "xfailed" if hasattr(report, "wasxfail") else "skipped"


def run_suite(kind: str, payload: Path, *, collect: bool = False, xml: Path | None = None) -> int:
    observer = Observer()
    path = "tests" if kind == "regression" else str(TESTS / "test_feature.py")
    args = ["-q", "-p", "no:cacheprovider", "--rootdir=/",
            "-c", "/app/pyproject.toml", path]
    if kind == "feature":
        args.extend(["-o", "addopts="])
    if collect:
        args.append("--collect-only")
    if xml:
        args.extend(["--junitxml", str(xml)])
    status = pytest.main(args, plugins=[observer])
    write_json(payload, {
        "exit_code": int(status),
        "selected": observer.selected,
        "results": observer.results,
        "coverage": observer.coverage,
    })
    return int(status)


def suite(logs: Path, kind: str, *, collect: bool = False) -> dict:
    raw = logs / f".{kind}-pytest.json"
    args = [sys.executable, str(Path(__file__).resolve()), "suite", kind, str(raw)]
    args += ["--collect"] if collect else ["--xml", str(logs / f"{kind}.xml")]
    with (logs / f"{kind}.log").open("wb") as trace:
        result = subprocess.run(args, cwd=REPO, stdout=trace, stderr=subprocess.STDOUT,
                                timeout=450, check=False)
    if not raw.is_file():
        raise RuntimeError(f"Pytest did not write a {kind} result (exit {result.returncode}).")
    try:
        payload = load(raw)
    finally:
        raw.unlink(missing_ok=True)
    if result.returncode not in {0, 1} or result.returncode != payload["exit_code"]:
        raise RuntimeError(f"Pytest could not complete {kind} (exit {result.returncode}).")
    return payload


def counts(report: dict) -> dict:
    return {
        "selected": len(report["selected"]),
        **{status: count for status, count in sorted(Counter(report["results"].values()).items())},
    }


def verify_origin(base: str) -> None:
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    if actual != base:
        raise RuntimeError(f"Checkout HEAD is {actual}. Expected {base}.")


def regressions_intact(base: str) -> bool:
    changed = subprocess.run(
        ["git", "diff", "--quiet", base, "--", "tests", "pyproject.toml"],
        cwd=REPO, check=False,
    )
    if changed.returncode > 1:
        raise RuntimeError("Git could not verify the original regression suite.")
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", "tests"],
        cwd=REPO, text=True,
    )
    return changed.returncode == 0 and not untracked.strip()


def baseline(logs: Path, base: str) -> int:
    verify_origin(base)
    if not regressions_intact(base):
        raise RuntimeError("The regression suite is not clean.")
    result = suite(logs, "regression")
    eligible = sorted(node for node, outcome in result["results"].items() if outcome == "passed")
    if result["exit_code"] != 0 or len(result["selected"]) != len(result["results"]) or not eligible:
        raise RuntimeError("The pinned upstream suite did not pass.")
    write_json(logs / "baseline.json", {
        "commit": base,
        "python": sys.version.split()[0],
        "pytest": pytest.__version__,
        "counts": counts(result),
        "pass_to_pass": eligible,
        "upstream_states": result["results"],
    })
    return 0


def evaluate(logs: Path, *, mutation: bool) -> int:
    reward_file = logs / "reward.txt"
    reward_file.unlink(missing_ok=True)
    expected_feature = set(load(TESTS / "fail_to_pass.json"))
    expected_regression = set(load(TESTS / "pass_to_pass.json"))
    if not expected_feature or not expected_regression:
        raise RuntimeError("A grading manifest is empty.")

    regression_check = None
    if not mutation:
        base = load(TESTS / "baseline_commit.json")["commit"]
        verify_origin(base)
        if regressions_intact(base):
            report = suite(logs, "regression")
            changed_behavior = sum(report["results"].get(node) != "passed" for node in expected_regression)
            regression_check = {
                **counts(report),
                "required": len(expected_regression),
                "required_not_passing": changed_behavior,
                "ok": report["exit_code"] == 0 and changed_behavior == 0,
            }
        else:
            regression_check = {"ok": False, "reason": "The original tests or pytest configuration changed."}

    report = suite(logs, "feature")
    if set(report["selected"]) != expected_feature or len(report["results"]) != len(expected_feature):
        raise RuntimeError("Executed feature tests differ from their manifest.")
    feature = counts(report)
    feature_passes = feature.get("passed", 0)
    if feature.get("error", 0):
        raise RuntimeError("A feature fixture raised an error. See feature.xml.")
    reward = feature_passes / len(expected_feature)
    if regression_check is not None and not regression_check["ok"]:
        reward = 0.0
    write_json(logs / "evaluation.json", {
        "reward": reward, "regression": regression_check, "feature": feature, "invalid": None,
    })
    reward_file.write_text(f"{reward}\n", encoding="ascii")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    internal = sub.add_parser("suite")
    internal.add_argument("kind", choices=("regression", "feature"))
    internal.add_argument("payload", type=Path)
    internal.add_argument("--collect", action="store_true")
    internal.add_argument("--xml", type=Path)
    for action in ("baseline", "plan", "evaluate", "mutate"):
        entry = sub.add_parser(action)
        entry.add_argument("--logs", type=Path, required=True)
        if action == "baseline":
            entry.add_argument("--commit", required=True)
    args = parser.parse_args()
    os.chdir(REPO)
    if args.action == "suite":
        return run_suite(args.kind, args.payload, collect=args.collect, xml=args.xml)

    args.logs.mkdir(parents=True, exist_ok=True)
    try:
        if args.action == "baseline":
            return baseline(args.logs, args.commit)
        if args.action == "plan":
            report = suite(args.logs, "feature", collect=True)
            write_json(args.logs / "feature-plan.json", {
                "nodes": sorted(report["selected"]),
                "coverage": report["coverage"],
            })
            return 0
        return evaluate(args.logs, mutation=args.action == "mutate")
    except (RuntimeError, subprocess.SubprocessError, OSError, ValueError) as exc:
        write_json(args.logs / "evaluation.json", {"reward": None, "invalid": str(exc)})
        print(f"Verifier could not complete: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
