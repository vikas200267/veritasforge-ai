from __future__ import annotations

import json
from pathlib import Path

import click

from . import __version__
from .common import ROOT, FactoryError
from .config import configuration
from .evidence import audit_run
from .orchestrator import contracts, run
from .repository import analyze, novelty, upstream_ref, verify_checkout


@click.group()
@click.version_option(__version__)
def cli() -> None:
    """Generate and validate benchmarks for Pallets Click."""


@cli.command()
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path),
              default=ROOT / "repositories/click", show_default=True)
@click.option("--commit", help="Full Git commit for the configured Click release.")
@click.option("--output", type=click.Path(file_okay=False, path_type=Path), default=ROOT,
              help="Directory for task packages and evidence.")
@click.option("--count", type=click.IntRange(min=1, max=5), default=5, show_default=True)
@click.option("--task", "task_ids", multiple=True, help="Limit a seeded rerun to specified task IDs.")
@click.option("--seed", type=int, default=20261203, show_default=True)
@click.option("--validate", is_flag=True, help="Require Docker, Harbor NOP/Oracle and all quality gates.")
@click.option("--mutation-test/--no-mutation-test", default=True, show_default=True)
@click.option("--provider", type=click.Choice(("seeded", "openai", "anthropic")), default="seeded", show_default=True)
def generate(repo, commit, output, count, task_ids, seed, validate, mutation_test, provider) -> None:
    """Generate task packages and optionally validate them."""
    try:
        config, policy = configuration(commit)
        if task_ids and (provider != "seeded" or len(task_ids) != count or len(set(task_ids)) != count):
            raise FactoryError("Use one distinct --task per requested candidate with the seeded provider.")
        model = None
        if provider != "seeded":
            from .model_provider import ModelProvider

            model = ModelProvider(seed, provider)
        summary = run(repo.resolve(), config, policy, output.resolve(), count, seed,
                      validate=validate, mutation_test=mutation_test, report=click.echo,
                      provider=model, task_ids=task_ids)
    except FactoryError as exc:
        raise click.ClickException(str(exc)) from exc
    evidence = output.resolve() / "evidence" / summary["run_id"]
    click.echo(f"{summary['accepted']}/{count} accepted · {evidence / 'report.html'}")
    if summary["state"] == "invalid":
        raise click.ClickException(summary["failure"])
    if validate and summary["state"] != "complete":
        raise click.ClickException(f"{count - summary['accepted']} requested tasks did not reach all quality gates.")


@cli.command()
@click.argument("report", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output", type=click.Path(exists=True, file_okay=False, path_type=Path),
              help="Root containing tasks/ if the evidence was moved out of the original output.")
def audit(report: Path, output: Path | None) -> None:
    """Check a completed run's summary.json, packages and Harbor evidence offline."""
    try:
        result = audit_run(report.resolve(), output.resolve() if output else None)
    except (FactoryError, OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["passed"]:
        raise click.exceptions.Exit(1)


@cli.command("inspect")
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path),
              default=ROOT / "repositories/click", show_default=True)
def inspect_repo(repo: Path) -> None:
    """List anchored opportunities and checks against the latest Click main."""
    try:
        config, _ = configuration()
        repo = repo.resolve()
        integrity = verify_checkout(repo, config)
        base = analyze(repo, config.commit)
        upstream = analyze(repo, upstream_ref(repo, config))
        observations = [
            {"id": item.id, **base.opportunity(item), "novelty": novelty(item, base, upstream)}
            for item in contracts() if item.anchor in base.symbols
        ]
    except FactoryError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps({"baseline": integrity, "module_count": len(base.modules),
                           "opportunities": observations}, ensure_ascii=False, indent=2))
