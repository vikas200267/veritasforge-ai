"""Evaluate independently reset reference variants in a network-disabled container."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time


INPUTS = Path("/inputs")
LOGS = Path("/logs/verifier")
REPO = Path("/app")


def reset() -> None:
    subprocess.run(
        ["git", "restore", "--source=HEAD", "--staged", "--worktree", "--", "src/click"],
        cwd=REPO, check=True,
    )
    subprocess.run(["git", "clean", "-fd", "--", "src/click"], cwd=REPO, check=True)


def run_variant(item: dict) -> dict:
    reset()
    name = item["id"]
    target = LOGS / name
    target.mkdir(parents=True, exist_ok=True)
    patch = item.get("patch")
    commands = []
    if patch:
        path = str(INPUTS / patch)
        commands.extend((["git", "apply", "--check", path], ["git", "apply", path]))
    commands.extend((
        [sys.executable, "-c", "import click; import click.testing"],
        [sys.executable, "/tests/grade.py", "mutate", "--logs", str(target)],
    ))
    started = time.monotonic()
    try:
        with (target / "docker.log").open("wb") as log:
            for args in commands:
                result = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, cwd=REPO,
                                        check=False, timeout=120)
                if result.returncode:
                    break
        evaluation = target / "evaluation.json"
        detail = json.loads(evaluation.read_text(encoding="utf-8")) if evaluation.is_file() else {
            "reward": None, "invalid": "Variant patch or verifier could not run.",
        }
        return {**detail, "returncode": result.returncode, "seconds": round(time.monotonic() - started, 3)}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"reward": None, "invalid": str(exc), "returncode": 2}


def main() -> None:
    items = json.loads((INPUTS / "batch.json").read_text(encoding="utf-8"))
    results = {item["id"]: run_variant(item) for item in items}
    (LOGS / "batch-results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
