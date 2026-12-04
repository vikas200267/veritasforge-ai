from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree

from .common import FactoryError, digest, read_json
from .config import Policy
from .packager import hashes
from .quality import EXPECTED_REWARDS, acceptable


def _read[T](path: Path, kind: type[T]) -> T:
    try:
        value = read_json(path)
    except ValueError as exc:
        raise FactoryError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, kind):
        raise FactoryError(f"Expected a JSON {kind.__name__} in {path}.")
    return value


def _path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str):
        raise FactoryError(f"Missing relative path in {root}.")
    parts = relative.split("/")
    if any(part in {"", ".", ".."} or "\\" in part or ":" in part for part in parts):
        raise FactoryError(f"Unsafe relative path in {root}: {relative!r}")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise FactoryError(f"Evidence path contains a link: {path}")
    return path


def _case_count(package: Path, name: str, expected: int) -> None:
    path = _path(package, f"tests/{name}.json")
    cases = _read(path, list)
    if (type(expected) is not int or expected < 1 or len(cases) != expected
            or any(not isinstance(case, str) or not case for case in cases)
            or len(set(cases)) != expected):
        raise FactoryError(f"Expected {expected} distinct test cases in {path}.")


def _reward_matches(value: object, expected: float) -> bool:
    return type(value) in (int, float) and value == expected


def _check_junit(path: Path, *, tests: int, failures: int, skipped: int) -> None:
    data = path.read_text(encoding="utf-8")
    if "<!DOCTYPE" in data:
        raise FactoryError(f"Unexpected document type in {path}.")
    try:
        xml = ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        raise FactoryError(f"Invalid JUnit XML in {path}: {exc}") from exc
    suites = [xml] if xml.tag == "testsuite" else xml.findall("testsuite")
    expected = {"tests": tests, "failures": failures, "errors": 0, "skipped": skipped}
    if len(suites) != 1 or any(suites[0].get(key) != str(value) for key, value in expected.items()):
        raise FactoryError(f"JUnit counts disagree with the verifier in {path}.")


def _check_trial(
    trial: dict, root: Path, *, task_id: str, package_digest: str, features: int, regressions: int,
) -> str:
    agent = trial["agent"]
    name = f"{agent}-{trial['repeat']}"
    reward = EXPECTED_REWARDS[agent]
    result = _path(root, trial.get("result_file"))
    parts = result.relative_to(root).parts
    if (len(parts) != 4 or parts[0] not in {name, f"{name}-retry"}
            or parts[1] != name or parts[3] != "result.json"):
        raise FactoryError(f"Harbor result path does not match trial {name}: {result}")

    raw = _read(result, dict)
    raw_id = raw.get("id")
    try:
        raw_reward = raw["verifier_result"]["rewards"]["reward"]
        raw_agent = raw["agent_info"]["name"]
    except (KeyError, TypeError) as exc:
        raise FactoryError(f"Harbor result lacks agent or reward data: {result}") from exc
    if (not isinstance(raw_id, str) or not raw_id or raw.get("exception_info") is not None
            or raw.get("task_name") != task_id or raw.get("trial_name") != parts[2]
            or raw_agent != agent or not _reward_matches(raw_reward, reward)
            or type(trial.get("exit_code")) is not int or trial["exit_code"] != 0
            or trial.get("invalid") is not None or not _reward_matches(trial.get("reward"), reward)):
        raise FactoryError(f"Harbor result does not support the recorded {name} outcome: {result}")

    lock = _read(_path(result.parent, "lock.json"), dict).get("task")
    if not isinstance(lock, dict) or lock.get("name") != task_id or lock.get("digest") != package_digest:
        raise FactoryError(f"Harbor lock does not match the task package for {name}: {result.parent}")

    verifier = _path(result.parent, "verifier")
    evaluation = _read(_path(verifier, "evaluation.json"), dict)
    if (evaluation != trial.get("evaluation") or evaluation.get("invalid") is not None
            or not _reward_matches(evaluation.get("reward"), reward)):
        raise FactoryError(f"Verifier result does not support the recorded {name} outcome: {verifier}")
    reward_file = _path(verifier, "reward.txt")
    if float(reward_file.read_text(encoding="ascii").strip()) != reward:
        raise FactoryError(f"Recorded reward disagrees with the verifier in {reward_file}.")

    outcome = "failed" if agent == "nop" else "passed"
    if evaluation.get("feature") != {"selected": features, outcome: features}:
        raise FactoryError(f"Incomplete feature verification for {name}: {verifier}")
    _check_junit(_path(verifier, "feature.xml"), tests=features,
                 failures=features if agent == "nop" else 0, skipped=0)

    regression = evaluation.get("regression")
    if (not isinstance(regression, dict) or regression.get("ok") is not True
            or regression.get("required") != regressions or regression.get("required_not_passing") != 0
            or regression.get("failed", 0) or regression.get("error", 0)
            or type(regression.get("passed")) is not int or regression["passed"] < regressions):
        raise FactoryError(f"Incomplete regression verification for {name}: {verifier}")
    selected = regression.get("selected")
    skipped = [regression.get(key, 0) for key in ("skipped", "xfailed")]
    xpassed = regression.get("xpassed", 0)
    if (type(selected) is not int or any(type(count) is not int or count < 0 for count in (*skipped, xpassed))
            or selected != regression["passed"] + xpassed + sum(skipped)):
        raise FactoryError(f"Invalid regression counts for {name}: {verifier}")
    _check_junit(_path(verifier, "regression.xml"), tests=selected, failures=0, skipped=sum(skipped))
    return raw_id


def verify_task_evidence(
    package: Path, evidence: Path, *, task_id: str, commit: str, repetitions: int,
    feature_count: int, regression_count: int,
) -> dict:
    """Verify the package bytes and link them to each original Harbor trial lock."""
    manifest_path = _path(evidence, "package-sha256.json")
    manifest = _read(manifest_path, dict)
    actual = hashes(package)
    patch_hash = actual.get("solution/reference.patch")
    changed = sorted(name for name in actual.keys() | manifest.keys()
                     if name not in actual or actual[name] != manifest.get(name))
    if not patch_hash or changed:
        names = ", ".join(changed) or "solution/reference.patch"
        raise FactoryError(f"Package files differ from {manifest_path.name}: {names}")

    baseline = _read(_path(package, "tests/baseline_commit.json"), dict)
    if not isinstance(commit, str) or not commit or baseline.get("commit") != commit:
        raise FactoryError(f"Package baseline commit does not match the run: {package}")
    _case_count(package, "fail_to_pass", feature_count)
    _case_count(package, "pass_to_pass", regression_count)

    # Harbor 0.25.0 includes every file in the generated single-step package in its task lock.
    fingerprint = "".join(f"{name}\0{actual[name]}\n" for name in sorted(actual))
    package_digest = "sha256:" + digest(fingerprint.encode("utf-8"))
    trials = _read(_path(evidence, "harbor-runs.json"), list)
    expected = {(agent, repeat) for agent in EXPECTED_REWARDS for repeat in range(1, repetitions + 1)}
    seen = set()
    trial_ids = set()
    evaluations = {}
    for trial in trials:
        if (not isinstance(trial, dict) or not isinstance(trial.get("agent"), str)
                or type(trial.get("repeat")) is not int):
            raise FactoryError(f"Invalid Harbor trial entry: {evidence}")
        key = (trial["agent"], trial["repeat"])
        if key not in expected or key in seen:
            raise FactoryError(f"Unexpected or duplicate Harbor trial {key}: {evidence}")
        seen.add(key)
        raw_id = _check_trial(trial, _path(evidence, "harbor"), task_id=task_id,
                              package_digest=package_digest, features=feature_count, regressions=regression_count)
        if raw_id in trial_ids:
            raise FactoryError(f"Harbor result ID was reused for {key}: {evidence}")
        trial_ids.add(raw_id)
        first = evaluations.setdefault(trial["agent"], trial["evaluation"])
        if first != trial["evaluation"]:
            raise FactoryError(f"Verifier outcomes changed between {trial['agent']} repeats: {evidence}")
    if seen != expected:
        raise FactoryError(f"Missing Harbor trials {sorted(expected - seen)}: {evidence}")
    return {"file_hashes": manifest_path.name, "patch_sha256": patch_hash, "package_digest": package_digest,
            "package_files": len(actual), "harbor_trials": len(seen)}


def audit_run(report: Path, output: Path | None = None) -> dict:
    run = _read(report, dict)
    entries = run.get("tasks")
    if not isinstance(entries, list) or any(not isinstance(task, dict) for task in entries):
        raise FactoryError(f"Missing task list in {report}.")
    accepted = [task for task in entries if task.get("status") == "accepted"]
    if (run.get("state") != "complete" or not accepted or len(accepted) != run.get("accepted")
            or len(accepted) != run.get("requested")):
        raise FactoryError(f"Expected a complete run with the requested number of accepted tasks: {report}")

    policy = Policy.model_validate(run.get("policy"))
    baseline = run.get("baseline_counts")
    if not isinstance(baseline, dict):
        raise FactoryError(f"Missing baseline counts in {report}.")
    if output is None:
        if report.parent.parent.name != "evidence":
            raise FactoryError("Pass --output to locate task packages for a relocated evidence run.")
        output = report.parent.parent.parent

    results = []
    seen = set()
    for task in accepted:
        task_id = task.get("id")
        try:
            if not isinstance(task_id, str) or "/" in task_id or task_id in seen:
                raise FactoryError("Missing or duplicate accepted task ID.")
            seen.add(task_id)
            package = _path(output, task.get("package"))
            if not package.is_relative_to(output / "tasks") or package.name != task_id:
                raise FactoryError(f"Accepted task package has an unexpected path: {package}")
            gates = task.get("gates")
            if (not isinstance(gates, dict) or any(not isinstance(gate, dict) for gate in gates.values())
                    or not acceptable(gates)):
                raise FactoryError("The run summary does not record all quality gates as passed.")
            detail = verify_task_evidence(
                package, _path(report.parent, task_id), task_id=task_id, commit=run.get("commit"),
                repetitions=policy.repetitions, feature_count=task.get("feature_cases"),
                regression_count=baseline.get("passed"),
            )
        except (FactoryError, OSError, ValueError) as exc:
            results.append({"id": task_id, "passed": False, "error": str(exc)})
        else:
            results.append({"id": task_id, "passed": True, **detail})
    return {"run_id": run.get("run_id"), "passed": all(result["passed"] for result in results), "tasks": results}
