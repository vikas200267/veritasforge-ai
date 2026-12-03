from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


class FactoryError(RuntimeError):
    """A project input or execution failure that can be reported to an operator."""


def command(
    args: list[str],
    cwd: Path | None = None,
    *,
    timeout: int = 120,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    defaults = {**os.environ, "PYTHONUTF8": "1", "NO_COLOR": "1"}
    if env:
        defaults.update(env)
    try:
        result = subprocess.run(
            args, cwd=cwd, env=defaults, timeout=timeout, capture_output=True,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FactoryError(f"{args[0]} could not complete: {exc}") from exc
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise FactoryError(f"{' '.join(args)} exited {result.returncode}: {detail[-3000:]}")
    return result


def git(repo: Path, *args: str, **kwargs: Any) -> str:
    return command(["git", "-c", "core.autocrlf=false", "-C", str(repo), *args], **kwargs).stdout


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, encoding="utf-8", newline="\n", mode="w", delete=False,
    ) as output:
        temporary = Path(output.name)
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
