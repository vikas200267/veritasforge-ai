from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlparse

import networkx as nx

from .common import FactoryError, git
from .config import Contract, Repository


@dataclass(frozen=True)
class Snapshot:
    commit: str
    modules: dict[str, ast.Module]
    symbols: dict[str, ast.AST]
    dependencies: nx.DiGraph

    def opportunity(self, contract: Contract) -> dict:
        module, _, name = contract.anchor.partition(":")
        anchor_node = self.symbols[contract.anchor]
        callers = set(nx.ancestors(self.dependencies, module))
        return {
            "anchor": contract.anchor,
            "kind": type(anchor_node).__name__,
            "line": anchor_node.lineno,
            "dependents": sorted(callers),
            "source_module": module,
            "symbol": name,
        }


def verify_checkout(repo: Path, config: Repository) -> dict:
    head = git(repo, "rev-parse", "HEAD").strip()
    top = Path(git(repo, "rev-parse", "--show-toplevel").strip()).resolve()
    if top != repo.resolve():
        raise FactoryError(f"{repo} is not the root of the Click checkout.")
    origin = git(repo, "remote", "get-url", "origin").strip()
    if origin.startswith("git@github.com:"):
        origin = "https://github.com/" + origin.removeprefix("git@github.com:")
    parsed = urlparse(origin)
    if parsed.hostname != "github.com" or parsed.path.strip("/").removesuffix(".git") != config.name:
        raise FactoryError("The checkout must originate from github.com/pallets/click.")
    if head != config.commit:
        raise FactoryError(f"Checkout HEAD is {head}. Expected {config.commit}.")
    if git(repo, "status", "--porcelain", "--untracked-files=all").strip():
        raise FactoryError("The baseline checkout has tracked or untracked changes.")
    return {"repository": config.name, "commit": head, "clean": True, "license": config.license}


def _symbols(module: str, body: list[ast.stmt], prefix: str = "") -> dict[str, ast.AST]:
    names = {}
    for item in body:
        if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = f"{prefix}{item.name}"
            names[f"{module}:{name}"] = item
            if isinstance(item, ast.ClassDef):
                names.update(_symbols(module, item.body, name + "."))
    return names


def analyze(repo: Path, ref: str) -> Snapshot:
    paths = git(repo, "ls-tree", "-r", "--name-only", ref, "src/click").splitlines()
    modules = {}
    symbols = {}
    graph = nx.DiGraph()
    for path in sorted(path for path in paths if path.endswith(".py")):
        module = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
        tree = ast.parse(git(repo, "show", f"{ref}:{path}"), filename=path)
        graph.add_node(module)
        modules[module] = tree
        symbols.update(_symbols(module, tree.body))
    for module, tree in modules.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level == 1:
                    targets = [f"click.{node.module}"] if node.module else [
                        f"click.{alias.name}" for alias in node.names
                    ]
                else:
                    targets = [node.module]
            elif isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            else:
                continue
            graph.add_edges_from((module, name) for name in targets if name in modules and name != module)
    return Snapshot(git(repo, "rev-parse", ref).strip(), modules, symbols, graph)


def upstream_ref(repo: Path, config: Repository) -> str:
    git(repo, "fetch", "--quiet", "--no-tags", config.url, config.upstream_branch, timeout=120)
    return git(repo, "rev-parse", "FETCH_HEAD").strip()


def novelty(contract: Contract, baseline: Snapshot, upstream: Snapshot) -> dict:
    hits: dict[str, list[str]] = {}
    for key, snapshot in (("baseline", baseline), ("upstream", upstream)):
        matches = []
        for identifier in contract.novelty_symbols:
            module, _, symbol = identifier.partition(":")
            owner, sep, parameter = symbol.partition("@")
            if not sep:
                if identifier in snapshot.symbols:
                    matches.append(identifier)
                continue
            node = snapshot.symbols.get(f"{module}:{owner}")
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                if any(arg.arg == parameter for arg in args):
                    matches.append(identifier)
        hits[key] = matches
    return {
        "upstream_commit": upstream.commit,
        "matches": hits,
        "passes": not any(hits.values()),
        "anchor_present": contract.anchor in baseline.symbols,
    }


def fingerprint(contract: Contract) -> tuple[str, set[str]]:
    terms = {
        token
        for req in contract.requirements
        for token in re.findall(r"[a-z][a-z0-9_]+", req.text.lower())
        if len(token) >= 4
    }
    return contract.subsystem, terms


def duplicates(contract: Contract, previous: list[Contract]) -> list[str]:
    subsystem, terms = fingerprint(contract)
    matches = []
    for other in previous:
        other_subsystem, other_terms = fingerprint(other)
        similarity = len(terms & other_terms) / len(terms | other_terms)
        if subsystem == other_subsystem or similarity >= 0.72:
            matches.append(other.id)
    return matches
