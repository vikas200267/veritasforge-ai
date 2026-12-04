from pathlib import Path
import subprocess

import pytest

from factory.common import FactoryError, write_json
from factory.orchestrator import Candidate, admit_candidate, contracts
from factory.quality import NAMES, gate
from factory.runner import HarborRunner


@pytest.mark.parametrize(
    ("outcomes", "expected_reward"),
    [
        (("process_timeout", 1.0), 1.0),
        (("EnvironmentStartTimeoutError", 1.0), 1.0),
        (("process_timeout", "process_timeout"), None),
        (("VerifierTimeoutError",), None),
        ((0.0,), 0.0),
    ],
)
def test_harbor_retries_only_startup_and_process_timeouts(tmp_path, monkeypatch, outcomes, expected_reward):
    calls = []

    def fake_command(args, **kwargs):
        if args[1] == "--version":
            return subprocess.CompletedProcess(args, 0, "0.25.0\n", "")
        logs = Path(args[args.index("-o") + 1])
        name = args[args.index("--job-name") + 1]
        outcome = outcomes[len(calls)]
        calls.append(logs)
        if outcome == "process_timeout":
            raise FactoryError("Harbor process timed out") from subprocess.TimeoutExpired(
                args, kwargs["timeout"], output=b"partial Harbor output",
            )
        trial = logs / name / "trial-1"
        if isinstance(outcome, str):
            write_json(trial / "result.json", {"exception_info": {"exception_type": outcome}})
            return subprocess.CompletedProcess(args, 1, "Harbor error", "")
        write_json(trial / "result.json", {"verifier_result": {"rewards": {"reward": outcome}}})
        write_json(trial / "verifier/evaluation.json", {"reward": outcome, "invalid": None})
        return subprocess.CompletedProcess(args, 0, "Harbor complete", "")

    monkeypatch.setenv("VERITASFORGE_HARBOR", "harbor")
    monkeypatch.setattr("factory.runner.command", fake_command)
    logs = tmp_path / "oracle-2"
    result = HarborRunner("0.25.0").trial(tmp_path / "task", "oracle", 2, logs)

    assert result["reward"] == expected_reward
    assert bool(result["invalid"]) is (expected_reward is None)
    assert calls == [logs, tmp_path / "oracle-2-retry"][:len(outcomes)]
    assert all((directory / "harbor.log").is_file() for directory in calls)
    if len(outcomes) == 2:
        assert result["previous_attempt"]["invalid"]
        assert result["previous_attempt"]["log_directory"] == logs.name
        assert result["log_directory"] == "oracle-2-retry"
    if outcomes[0] == "process_timeout":
        assert "partial Harbor output" in (logs / "harbor.log").read_text(encoding="utf-8")


def test_failed_candidate_does_not_block_an_alternative_in_its_subsystem(tmp_path):
    original = contracts()[0]
    selected = []

    def admit(task_id, passes):
        contract = original.model_copy(update={"id": task_id})
        gates = {}
        for name in NAMES:
            gate(gates, name, passes or name != "G07", {})
        candidate = Candidate(contract, tmp_path, tmp_path / task_id, gates, 1, [])
        return admit_candidate(candidate, selected, validate=True, limit_reached=False, failure=None)

    assert admit(original.id, False)["status"] == "rejected"
    assert not selected
    fallback = admit("vf-006-duration-fallback", True)
    assert fallback["status"] == "accepted"
    assert [item.id for item in selected] == [fallback["id"]]
    duplicate = admit("vf-007-duration-duplicate", True)
    assert duplicate["status"] == "rejected"
    assert duplicate["gates"]["G10"]["detail"]["duplicates"] == [fallback["id"]]
