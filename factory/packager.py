from __future__ import annotations

import json
from pathlib import Path

from .common import FactoryError, ROOT, digest, write_json, write_text
from .config import Contract, Repository

TEMPLATES = ROOT / "templates"


def environment(path: Path, repo: Repository) -> dict:
    dockerfile = (TEMPLATES / "Dockerfile").read_text(encoding="utf-8")
    for key in ("image", "url", "commit"):
        dockerfile = dockerfile.replace(f"@{key.upper()}@", getattr(repo, key))
    requirements = (TEMPLATES / "verifier-requirements.txt").read_text(encoding="utf-8")
    write_text(path / "Dockerfile", dockerfile)
    write_text(path / "verifier-requirements.txt", requirements)
    return {
        "base_image": repo.image,
        "dockerfile_sha256": digest(dockerfile.encode()),
        "requirements_sha256": digest(requirements.encode()),
    }


def package(path: Path, repo: Repository, contract: Contract, tests: str, patch: str) -> None:
    path.mkdir()
    environment(path / "environment", repo)
    bullets = "\n".join(f"- **{item.id}** {item.text}" for item in contract.requirements)
    instructions = (
        f"# {contract.title}\n\n{contract.summary}\n\n"
        f"The checkout is at {repo.name} release {repo.release} ({repo.commit}). Work in /app.\n\n"
        f"## Requirements\n\n{bullets}\n\n"
        f"## Example\n\n{chr(96) * 3}python\n{contract.example}\n{chr(96) * 3}\n\n"
        "Put production changes in src/click. Keep the existing tests and pytest configuration intact. "
        "Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.\n"
    )
    write_text(path / "instruction.md", instructions)

    meta = lambda value: json.dumps(value, ensure_ascii=False)
    config = f"""schema_version = "1.4"
base_commit = {meta(repo.commit)}
source = {meta(repo.url)}

[metadata]
name = {meta(contract.title)}
task_id = {meta(contract.id)}
category = "feature-development"
difficulty = {meta(contract.difficulty)}
subsystem = {meta(contract.subsystem)}
repository = {meta(repo.name)}
repository_url = {meta(repo.url)}
base_commit = {meta(repo.commit)}
license = {meta(repo.license)}
language = "python"

[agent]
timeout_sec = 300.0

[verifier]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
cpus = 1
memory_mb = 1536
storage_mb = 8192
network_mode = "no-network"
"""
    write_text(path / "task.toml", config)
    for target, source in [
        ("solution/solve.sh", "solve.sh"),
        ("tests/test.sh", "test.sh"),
        ("tests/grade.py", "grade.py"),
    ]:
        file = path / target
        content = (TEMPLATES / source).read_text(encoding="utf-8")
        write_text(file, content)
        if file.suffix == ".sh":
            file.chmod(0o755)
    write_text(path / "solution/reference.patch", patch)
    write_text(path / "tests/test_feature.py", tests)
    write_json(path / "tests/baseline_commit.json", {"commit": repo.commit})


def manifests(path: Path, feature_nodes: list[str], regression_nodes: list[str]) -> None:
    write_json(path / "tests/fail_to_pass.json", feature_nodes)
    write_json(path / "tests/pass_to_pass.json", regression_nodes)


def hashes(path: Path) -> dict[str, str]:
    if not path.is_dir():
        raise FactoryError(f"Package directory is missing: {path}")
    manifest = {}
    for entry in path.rglob("*"):
        if entry.is_symlink() or entry.is_junction():
            raise FactoryError(f"Package contains a filesystem link: {entry}")
        if entry.is_file():
            manifest[entry.relative_to(path).as_posix()] = digest(entry.read_bytes())
        elif not entry.is_dir():
            raise FactoryError(f"Package contains a non-regular file: {entry}")
    return dict(sorted(manifest.items()))
