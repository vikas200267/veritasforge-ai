from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from .common import FactoryError, ROOT, command, read_json, write_json, write_text


class DockerRunner:
    def __init__(self, image: str) -> None:
        self.image = image

    def build(self, environment: Path, evidence: Path) -> str:
        result = command(
            ["docker", "build", "--progress=plain", "-t", self.image, str(environment)],
            timeout=650, check=False,
        )
        write_text(evidence, result.stdout + result.stderr)
        if result.returncode:
            raise FactoryError(f"Docker image build failed. See {evidence}.")
        return command(["docker", "image", "inspect", "--format", "{{.Id}}", self.image]).stdout.strip()

    def run(
        self,
        args: list[str],
        logs: Path,
        *,
        tests: Path | None = None,
        inputs: Path | None = None,
        timeout: int = 540,
    ) -> dict:
        logs.mkdir(parents=True, exist_ok=True)
        options = ["docker", "run", "--rm", "--network", "none", "--cpus", "1",
                   "--memory", "1536m", "--env", "PYTHONHASHSEED=0"]
        mounts = [(logs, "/logs/verifier", False)]
        if tests is not None:
            mounts.append((tests, "/tests", True))
        if inputs is not None:
            mounts.append((inputs, "/inputs", True))
        for source, target, readonly in mounts:
            spec = f"type=bind,source={source.resolve()},target={target}"
            options += ["--mount", spec + (",readonly" if readonly else "")]
        started = time.monotonic()
        result = command([*options, self.image, *args], timeout=timeout, check=False)
        write_text(logs / "docker.log", result.stdout + result.stderr)
        return {"returncode": result.returncode, "seconds": round(time.monotonic() - started, 3)}

    def baseline(self, commit: str, logs: Path) -> dict:
        result = self.run(
            ["python", "/tests/grade.py", "baseline", "--commit", commit, "--logs", "/logs/verifier"],
            logs, tests=ROOT / "templates",
        )
        if result["returncode"]:
            raise FactoryError(f"The pinned upstream regression suite failed. See {logs}.")
        return read_json(logs / "baseline.json")

    def leakage(self, path: Path, commit: str, logs: Path) -> dict:
        expected_files = {"Dockerfile", "verifier-requirements.txt"}
        files = {file.name for file in (path / "environment").iterdir()}
        if files != expected_files:
            return {"ok": False, "context_files": sorted(files)}
        probe = (
            'test ! -e /tests && test ! -e /solution && test ! -e /candidate.patch'
            ' && test -z "$(git status --porcelain)" && git rev-parse HEAD'
        )
        result = self.run(["bash", "-ec", probe], logs)
        checkout = (logs / "docker.log").read_text(encoding="utf-8").strip()
        return {"ok": result["returncode"] == 0 and checkout == commit,
                "context_files": sorted(files), "checkpoint": checkout}

    def plan(self, path: Path, logs: Path) -> dict:
        result = self.run(
            ["python", "/tests/grade.py", "plan", "--logs", "/logs/verifier"],
            logs, tests=path / "tests",
        )
        if result["returncode"]:
            raise FactoryError(f"Feature test collection failed. See {logs}.")
        return read_json(logs / "feature-plan.json")

    def feature_batch(self, path: Path, variants: dict[str, Path | None], logs: Path) -> dict:
        if not variants:
            return {}
        inputs = logs.parent / f"{logs.name}-inputs"
        inputs.mkdir()
        control = []
        for name, patch in variants.items():
            filename = f"{name}.patch" if patch is not None else None
            if filename:
                shutil.copyfile(patch, inputs / filename)
            control.append({"id": name, "patch": filename})
        write_json(inputs / "batch.json", control)
        shutil.copyfile(ROOT / "templates/mutation_batch.py", inputs / "mutation_batch.py")
        args = ["python", "/inputs/mutation_batch.py"]
        timeout = max(900, 150 * len(variants))
        try:
            result = self.run(args, logs, tests=path / "tests", inputs=inputs, timeout=timeout)
        except FactoryError as exc:
            if not isinstance(exc.__cause__, subprocess.TimeoutExpired):
                raise
            write_text(logs / "timeout.txt", str(exc) + "\n")
            logs = logs.with_name(f"{logs.name}-retry")
            result = self.run(args, logs, tests=path / "tests", inputs=inputs, timeout=timeout)
        if result["returncode"]:
            raise FactoryError(f"The Docker feature batch failed. See {logs}.")
        payload = read_json(logs / "batch-results.json")
        if set(payload) != set(variants):
            raise FactoryError(f"The Docker feature batch returned incomplete results. See {logs}.")
        return {key: {**value, "log_directory": logs.name} for key, value in payload.items()}


class HarborRunner:
    def __init__(self, expected_version: str) -> None:
        bundled = ROOT / (".harbor/Scripts/harbor.exe" if os.name == "nt" else ".harbor/bin/harbor")
        executable = os.environ.get("VERITASFORGE_HARBOR") or shutil.which("harbor")
        self.executable = executable or (str(bundled) if bundled.is_file() else "")
        if not self.executable:
            raise FactoryError(f"Install Harbor {expected_version} and add it to PATH, or set VERITASFORGE_HARBOR.")
        self.version = command([self.executable, "--version"], timeout=30).stdout.strip()
        if self.version != expected_version:
            raise FactoryError(f"Harbor {expected_version} is required. Found {self.version!r}.")

    def trial(self, task: Path, agent: str, repeat: int, logs: Path) -> dict:
        trial, retry = self._trial_once(task, agent, repeat, logs)
        if not retry:
            return trial
        retry_logs = logs.with_name(f"{logs.name}-retry")
        recovered, _ = self._trial_once(task, agent, repeat, retry_logs)
        return {**recovered, "previous_attempt": trial}

    def _trial_once(self, task: Path, agent: str, repeat: int, logs: Path) -> tuple[dict, bool]:
        logs.mkdir(parents=True, exist_ok=False)
        name = f"{agent}-{repeat}"
        args = [
            self.executable, "run", "-p", str(task.resolve()), "-a", agent,
            "-k", "1", "--max-retries", "0", "-o", str(logs.resolve()), "--job-name", name, "-y", "-q",
        ]
        if repeat == 1:
            args.append("--no-delete")
        started = time.monotonic()
        record = {"agent": agent, "repeat": repeat, "log_directory": logs.name}
        try:
            result = command(args, timeout=1100, check=False,
                             env={"LITELLM_LOCAL_MODEL_COST_MAP": "True"})
            write_text(logs / "harbor.log", result.stdout + result.stderr)
            exit_code = result.returncode
        except FactoryError as exc:
            cause = exc.__cause__
            timed_out = isinstance(cause, subprocess.TimeoutExpired)
            trace = [str(exc)]
            if timed_out:
                for stream in (cause.stdout, cause.stderr):
                    if stream:
                        trace.append(stream.decode("utf-8", errors="replace") if isinstance(stream, bytes) else stream)
            write_text(logs / "harbor.log", "\n".join(trace) + "\n")
            return ({**record, "reward": None, "invalid": str(exc),
                     "seconds": round(time.monotonic() - started, 3)}, timed_out)

        job_dir = logs / name
        trials = sorted(job_dir.glob("*/result.json"))
        if len(trials) != 1:
            return ({**record, "reward": None, "invalid": f"Found {len(trials)} trial result files.",
                     "exit_code": exit_code, "seconds": round(time.monotonic() - started, 3)}, False)
        trial_path = trials[0]
        trial = read_json(trial_path)
        verifier = trial.get("verifier_result") or {}
        reward = (verifier.get("rewards") or {}).get("reward")
        exception = trial.get("exception_info")
        evaluation_path = trial_path.parent / "verifier" / "evaluation.json"
        evaluation = read_json(evaluation_path) if evaluation_path.is_file() else None
        valid_reward = type(reward) in (int, float) and 0 <= reward <= 1 and math.isfinite(reward)
        invalid = (
            exit_code != 0 or exception is not None or not valid_reward
            or evaluation is None or evaluation.get("invalid")
            or evaluation.get("reward") != reward
        )
        retry = isinstance(exception, dict) and exception.get("exception_type") == "EnvironmentStartTimeoutError"
        return {
            **record,
            "reward": None if invalid else reward,
            "invalid": exception or (
                "Harbor and verifier did not produce matching valid results." if invalid else None
            ),
            "exit_code": exit_code,
            "evaluation": evaluation,
            "result_file": trial_path.relative_to(logs.parent).as_posix(),
            "seconds": round(time.monotonic() - started, 3),
        }, retry
