import json

import pytest
from click.testing import CliRunner

from factory.cli import cli
from factory.common import digest, read_json, write_json, write_text
from factory.config import configuration
from factory.orchestrator import contracts
from factory.packager import hashes, manifests, package
from factory.quality import NAMES


@pytest.fixture
def completed_run(tmp_path):
    config, policy = configuration()
    task = contracts()[0]
    task_path = tmp_path / "tasks" / task.id
    task_path.parent.mkdir()
    package(task_path, config, task, "def test_one(): pass\n", "synthetic patch for evidence test")
    manifests(task_path, ["test_feature.py::test_one"], ["test_existing.py::test_two"])
    run = tmp_path / "evidence" / "test-run"
    evidence = run / task.id
    manifest = hashes(task_path)
    write_json(evidence / "package-sha256.json", manifest)
    checksum = digest("".join(f"{name}\0{sha}\n" for name, sha in manifest.items()).encode("utf-8"))
    trials = []
    for agent, reward, outcome in [("nop", 0.0, "failed"), ("oracle", 1.0, "passed")]:
        for repeat in range(1, policy.repetitions + 1):
            name = f"{agent}-{repeat}"
            # Exercise both the first-attempt and recovered trial path conventions.
            folder = f"{name}-retry" if repeat == 1 else name
            result = evidence / "harbor" / folder / name / f"{task.id}__{name}"
            evaluation = {"feature": {"selected": 1, outcome: 1}, "regression": {
                "selected": 2, "passed": 1, "skipped": 1, "required": 1, "required_not_passing": 0, "ok": True,
            }, "reward": reward, "invalid": None}
            raw_file = result / "result.json"
            write_json(raw_file, {
                "id": name, "task_name": task.id, "trial_name": result.name,
                "agent_info": {"name": agent}, "exception_info": None,
                "verifier_result": {"rewards": {"reward": reward}},
            })
            write_json(result / "lock.json", {"task": {"name": task.id, "digest": f"sha256:{checksum}"}})
            write_json(result / "verifier/evaluation.json", evaluation)
            write_text(result / "verifier/reward.txt", str(reward))
            write_text(result / "verifier/feature.xml", f'<testsuite tests="1" failures="{int(agent == "nop")}" errors="0" skipped="0"/>')
            write_text(result / "verifier/regression.xml", '<testsuite tests="2" failures="0" errors="0" skipped="1"/>')
            trials.append({"agent": agent, "repeat": repeat, "reward": reward, "invalid": None, "exit_code": 0,
                           "result_file": raw_file.relative_to(evidence / "harbor").as_posix(), "evaluation": evaluation})
    write_json(evidence / "harbor-runs.json", trials)
    report = run / "summary.json"
    write_json(report, {
        "run_id": run.name, "state": "complete", "commit": config.commit, "policy": policy.model_dump(),
        "baseline_counts": {"passed": 1}, "requested": 1, "accepted": 1, "tasks": [{
            "id": task.id, "status": "accepted", "feature_cases": 1,
            "package": task_path.relative_to(tmp_path).as_posix(), "gates": {key: {"passed": True} for key in NAMES},
        }],
    })
    return report, evidence, task_path


def check_audit(report, error=None):
    result = CliRunner().invoke(cli, ["audit", str(report)])
    assert result.exit_code == (1 if error else 0), result.output
    payload = json.loads(result.output)
    assert payload["passed"] is (error is None)
    proof = payload["tasks"][0]
    if error:
        assert error in proof["error"]
    else:
        assert proof["harbor_trials"] == 6
        assert proof["package_files"] == 12


def test_audit_passes_on_complete_evidence(completed_run):
    report, _, _ = completed_run
    check_audit(report)


def test_audit_binds_package_to_the_original_harbor_lock(completed_run):
    report, evidence, package_path = completed_run
    write_text(package_path / "solution/reference.patch", "different reference")
    check_audit(report, "Package files differ")
    write_json(evidence / "package-sha256.json", hashes(package_path))
    check_audit(report, "Harbor lock does not match")


def test_audit_rejects_duplicate_repeats_and_escaping_result_paths(completed_run):
    report, evidence, _ = completed_run
    path = evidence / "harbor-runs.json"
    trials = read_json(path)
    modified = [trials[0], *trials[:-1]]
    write_json(path, modified)
    check_audit(report, "duplicate Harbor trial")

    trials[0]["result_file"] = "../result.json"
    write_json(path, trials)
    check_audit(report, "Unsafe relative path")


def test_audit_checks_the_raw_harbor_reward(completed_run):
    report, evidence, _ = completed_run
    first_trial = read_json(evidence / "harbor-runs.json")[0]
    raw_file = evidence / "harbor" / first_trial["result_file"]
    raw = read_json(raw_file)
    raw["verifier_result"]["rewards"]["reward"] = 1.0
    write_json(raw_file, raw)
    check_audit(report, "Harbor result does not support")


def test_audit_checks_junit_counts(completed_run):
    report, evidence, _ = completed_run
    first_trial = read_json(evidence / "harbor-runs.json")[0]
    raw_file = evidence / "harbor" / first_trial["result_file"]
    write_text(raw_file.parent / "verifier/regression.xml", '<testsuite tests="1" failures="0" errors="0" skipped="0"/>')
    check_audit(report, "JUnit counts disagree")
