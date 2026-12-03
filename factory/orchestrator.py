from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import platform
import tempfile
import time
from uuid import uuid4

from . import __version__
from .common import FactoryError, ROOT, command, git, read_json, write_json
from .config import Contract, Policy, Repository
from .mutations import MUTATIONS, build_mutants
from .packager import environment, hashes, manifests, package
from .quality import acceptable, gate, harbor_gates, mutation_score, save_report
from .recipes import generate_reference
from .repository import analyze, duplicates, novelty, upstream_ref, verify_checkout
from .runner import DockerRunner, HarborRunner
from .test_generator import generate_tests


@dataclass
class Candidate:
    contract: Contract
    path: Path
    evidence: Path
    gates: dict
    feature_count: int
    mutants: list[dict]


def contracts() -> list[Contract]:
    return [Contract.model_validate(row) for row in read_json(ROOT / "config/feature_seeds.json")]


@contextmanager
def checkout(repo: Path, commit: str):
    with tempfile.TemporaryDirectory(prefix="vf-") as directory:
        path = Path(directory) / "click"
        git(repo, "worktree", "add", "--quiet", "--detach", str(path), commit)
        try:
            yield path
        finally:
            git(repo, "worktree", "remove", "--force", str(path))


def prepare_candidate(
    contract: Contract,
    path: Path,
    evidence: Path,
    repo: Path,
    config: Repository,
    docker: DockerRunner,
    baseline: dict,
    seed: int,
    with_mutations: bool,
    gates: dict,
    provider=None,
) -> Candidate:
    evidence.mkdir(parents=True, exist_ok=True)
    write_json(evidence / "contract.json", contract.model_dump(mode="json"))
    tests = generate_tests(contract, seed) if provider is None else provider.tests(contract)
    with checkout(repo, config.commit) as worktree:
        if provider is None:
            patch = generate_reference(worktree, contract.recipe)
            mutants = build_mutants(worktree, MUTATIONS[contract.recipe], evidence / "mutants") if with_mutations else []
        else:
            patch = provider.reference(contract, worktree)
            mutants = provider.mutations(contract, worktree, evidence / "mutants") if with_mutations else []
    package(path, config, contract, tests, patch)
    generated = docker.plan(path, evidence / "collection")
    expected = {requirement.id for requirement in contract.requirements}
    mapped = {name for name, tests in generated["coverage"].items() if tests}
    covered_nodes = {node for nodes in generated["coverage"].values() for node in nodes}
    feature_nodes = generated["nodes"]
    gate(gates, "G03", bool(feature_nodes) and mapped == expected and covered_nodes == set(feature_nodes),
         {"required": sorted(expected), "mapped": sorted(mapped), "feature_tests": len(feature_nodes)})
    manifests(path, feature_nodes, baseline["pass_to_pass"])
    manifest = hashes(path)
    write_json(evidence / "package-sha256.json", manifest)
    gate(gates, "G12", bool(manifest.get("solution/reference.patch")),
         {"file_hashes": "package-sha256.json", "patch_sha256": manifest.get("solution/reference.patch")})
    return Candidate(contract, path, evidence, gates, len(feature_nodes), mutants)


def validate_candidate(
    task: Candidate,
    docker: DockerRunner,
    harbor: HarborRunner,
    config: Repository,
    policy: Policy,
    report: Callable[[str], None],
) -> dict:
    gates = task.gates
    evidence = task.evidence
    probe = docker.leakage(task.path, config.commit, evidence / "isolation")
    gate(gates, "G09", probe["ok"], probe)

    expected = {"nop": 0.0, "oracle": 1.0}
    reference = task.path / "solution/reference.patch"
    smoke = docker.feature_batch(task.path, {"nop": None, "oracle": reference}, evidence / "feature-smoke")
    write_json(evidence / "feature-smoke.json", smoke)
    if any(smoke[name]["reward"] != value for name, value in expected.items()):
        reason = "The generated contract did not pass differential feature verification."
        gate(gates, "G11", all(not result.get("invalid") for result in smoke.values()), smoke)
        return finish_task(task, "rejected", reason)

    variants = {
        mutant["id"]: evidence / "mutants" / mutant["patch"]
        for mutant in task.mutants if mutant.get("status") != "invalid" and not mutant["equivalent"]
    }
    executions = docker.feature_batch(task.path, variants, evidence / "mutation-runs")
    outcomes = []
    for mutant in task.mutants:
        status = mutant.get("status")
        if status == "invalid":
            outcomes.append(mutant)
            continue
        if mutant["equivalent"]:
            outcomes.append({**mutant, "status": "equivalent"})
            continue
        result = executions[mutant["id"]]
        valid = not result.get("invalid") and result["returncode"] == 0
        if not valid:
            status = "invalid"
        elif result["reward"] < 1.0 and result["feature"].get("failed", 0):
            status = "killed"
        else:
            status = "survived"
        outcomes.append({**mutant, "status": status, "execution": result})

    scores = mutation_score(outcomes)
    write_json(evidence / "mutation.json", {**scores, "mutants": outcomes})
    gate(gates, "G07", scores["score"] is not None and scores["score"] >= policy.minimum_mutation_score,
         {**scores, "threshold": policy.minimum_mutation_score})
    display = f"{scores['score']:.1%}" if scores["score"] is not None else "unmeasured"
    report(f"{task.contract.id} · mutation {display}, starting Harbor")

    trials = []
    with ThreadPoolExecutor(max_workers=2) as agents:
        for repeat in range(1, policy.repetitions + 1):
            pending = [
                agents.submit(harbor.trial, task.path, agent, repeat, evidence / "harbor" / f"{agent}-{repeat}")
                for agent in expected
            ]
            for future in pending:
                trial = future.result()
                trials.append(trial)
                write_json(evidence / "harbor-runs.json", trials)
                report(f"{task.contract.id} · {trial['agent']} {repeat}/{policy.repetitions} → {trial['reward']}")
            if any(trial.get("invalid") or trial.get("reward") != expected[trial["agent"]]
                   for trial in trials):
                break
    harbor_gates(gates, trials, policy.repetitions, task.feature_count)
    invalid = [result for result in trials if result.get("invalid")]
    invalid_mutants = scores["counts"].get("invalid", 0)
    gate(gates, "G11", not invalid and not invalid_mutants,
         {"invalid_trials": len(invalid), "invalid_mutants": invalid_mutants})
    return finish_task(task, "accepted" if acceptable(gates) else "rejected")


def finish_task(task: Candidate, status: str, reason: str | None = None) -> dict:
    result = {"id": task.contract.id, "title": task.contract.title, "status": status,
              "gates": task.gates, "feature_cases": task.feature_count}
    if reason:
        result["reason"] = reason
    write_json(task.evidence / "disposition.json", result)
    return result


def run(
    repo: Path,
    config: Repository,
    policy: Policy,
    output: Path,
    count: int,
    seed: int,
    *,
    validate: bool,
    mutation_test: bool,
    report: Callable[[str], None],
    provider=None,
    task_ids: tuple[str, ...] = (),
) -> dict:
    started = time.monotonic()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:4]
    evidence = output / "evidence" / run_id
    evidence.mkdir(parents=True)
    summary = {
        "run_id": run_id, "factory_version": __version__, "seed": seed,
        "generator": provider.label if provider else "seeded",
        "repository": config.name, "commit": config.commit,
        "requested": count, "accepted": 0, "tasks": [], "state": "running",
        "policy": policy.model_dump(),
        "host_python": platform.python_version(),
    }
    try:
        integrity = verify_checkout(repo, config)
        current = upstream_ref(repo, config)
        baseline_source = analyze(repo, config.commit)
        upstream_source = analyze(repo, current)
        pool = contracts() if provider is None else provider.opportunities(baseline_source, count)
        if task_ids:
            pool = [item for item in pool if item.id in task_ids]
        opportunities = [item for item in pool if item.anchor in baseline_source.symbols]
        if len(opportunities) < count:
            raise FactoryError(f"Found only {len(opportunities)} eligible source anchors for {count} tasks.")
        write_json(evidence / "inventory.json", {
            "baseline_commit": config.commit, "upstream_commit": current,
            "modules": sorted(baseline_source.modules),
            "symbols": sorted(baseline_source.symbols),
            "edges": sorted(baseline_source.dependencies.edges),
            "opportunities": {
                item.id: baseline_source.opportunity(item) for item in opportunities
            },
        })

        review_file = ROOT / "config/upstream_review.json"
        if review_file.is_file():
            write_json(evidence / "upstream-review.json", read_json(review_file))
        environment_path = evidence / "environment"
        summary["environment"] = environment(environment_path, config)
        image = "veritasforge-click:" + config.commit[:8] + "-" + summary["environment"]["dockerfile_sha256"][:8]
        docker = DockerRunner(image)
        harbor = HarborRunner(policy.harbor_version) if validate else None
        summary["harbor_version"] = harbor.version if harbor else None
        summary["docker_version"] = command(["docker", "version", "--format", "{{.Server.Version}}"]).stdout.strip()
        summary["git_version"] = command(["git", "--version"]).stdout.strip()
        summary["environment"]["image_id"] = docker.build(environment_path, evidence / "build.log")
        report(f"Checking the complete upstream suite in Docker at {config.commit[:8]}")
        baseline = docker.baseline(config.commit, evidence / "baseline")
        summary["baseline_counts"] = baseline["counts"]
        summary["environment"]["python"] = baseline["python"]
        summary["environment"]["pytest"] = baseline["pytest"]
        report(f"Upstream passed: {baseline['counts']['passed']} tests")

        staging = output / "build" / run_id
        staging.mkdir(parents=True)
        candidates = []
        chosen = []
        for item in opportunities:
            if len(candidates) >= count and provider is None:
                break
            task_evidence = evidence / item.id
            task_evidence.mkdir(exist_ok=True)
            gates = {}
            novelty_check = novelty(item, baseline_source, upstream_source)
            duplicate_ids = duplicates(item, chosen)
            gate(gates, "G01", True, integrity)
            gate(gates, "G02", novelty_check["passes"], novelty_check)
            gate(gates, "G10", not duplicate_ids, {"duplicates": duplicate_ids, "subsystem": item.subsystem})
            if not novelty_check["passes"] or duplicate_ids:
                placeholder = Candidate(item, staging / item.id, task_evidence, gates, 0, [])
                summary["tasks"].append(finish_task(placeholder, "rejected", "Novelty or diversity check failed."))
                continue
            try:
                task = prepare_candidate(item, staging / item.id, task_evidence, repo, config, docker,
                                         baseline, seed, mutation_test, gates, provider)
                candidates.append(task)
                chosen.append(item)
            except (FactoryError, SyntaxError, ValueError, OSError) as exc:
                placeholder = Candidate(item, staging / item.id, task_evidence, gates, 0, [])
                summary["tasks"].append(finish_task(placeholder, "rejected", str(exc)))

        def validate_task(task: Candidate) -> dict:
            if not task.gates["G03"]["passed"]:
                return finish_task(task, "rejected", "Feature cases do not cover the entire behavioral contract.")
            if harbor is None:
                return finish_task(task, "draft")
            try:
                return validate_candidate(task, docker, harbor, config, policy, report)
            except (FactoryError, ValueError, OSError, KeyError) as exc:
                gate(task.gates, "G11", False, str(exc))
                return finish_task(task, "rejected", str(exc))

        with ThreadPoolExecutor(max_workers=policy.maximum_workers) as workers:
            for candidate, result in zip(candidates, workers.map(validate_task, candidates), strict=True):
                status = result["status"]
                if status == "accepted" and summary["accepted"] >= count:
                    result = finish_task(candidate, "reserve")
                    status = "reserve"
                summary["tasks"].append(result)
                target = {"accepted": "tasks", "rejected": "rejected_tasks", "draft": "drafts",
                          "reserve": "drafts"}[status]
                destination = output / target / candidate.contract.id
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    destination = destination.parent / run_id / candidate.contract.id
                    destination.parent.mkdir(parents=True, exist_ok=True)
                candidate.path.rename(destination)
                result["package"] = destination.relative_to(output).as_posix()
                write_json(candidate.evidence / "disposition.json", result)
                summary["accepted"] += int(status == "accepted")
                save_report(evidence, summary)
        summary["state"] = "complete" if summary["accepted"] == count else ("rejected" if validate else "draft")
    except (FactoryError, SyntaxError, ValueError, OSError) as exc:
        summary["failure"] = str(exc)
        summary["state"] = "invalid"
    finally:
        summary["seconds"] = round(time.monotonic() - started, 2)
        save_report(evidence, summary)
    return summary
