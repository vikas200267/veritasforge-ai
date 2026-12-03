from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import Field, TypeAdapter

from .common import FactoryError, git
from .config import Contract, StrictModel
from .mutations import build_mutants
from .recipes import Editor, Mutation, patch_for
from .repository import Snapshot


class Edit(StrictModel):
    file: str = Field(pattern=r"^src/click/[a-zA-Z0-9_/]+\.py$")
    symbol: str = Field(pattern=r"^([a-zA-Z_][a-zA-Z0-9_.]*)?$")
    before: str = Field(min_length=4, max_length=4000)
    after: str = Field(max_length=7000)


class ProposedMutation(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]+$")
    file: str = Field(pattern=r"^src/click/[a-zA-Z0-9_/]+\.py$")
    before: str = Field(min_length=4, max_length=1000)
    after: str = Field(max_length=1000)
    requirement: str = Field(pattern=r"^R[1-9][0-9]*$")
    behavior: str = Field(min_length=8, max_length=300)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


class ModelProvider:
    """Independent discovery, verifier, reference and mutation model requests."""

    def __init__(self, seed: int, service: str) -> None:
        self.seed = seed
        self.service = service
        self.model = os.environ.get("VERITASFORGE_MODEL", "")
        if service == "openai":
            self.key = os.environ.get("OPENAI_API_KEY", "")
            self.base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        else:
            self.key = os.environ.get("ANTHROPIC_API_KEY", "")
            self.base = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
            self.base = self.base.removesuffix("/v1")
        if not self.model or not self.key:
            raise FactoryError(f"Set VERITASFORGE_MODEL and {service.upper()}_API_KEY to use the model backend.")
        self.label = f"{service}/{self.model}"

    def _request(self, role: str, content: str) -> dict:
        system = (
            "You are generating a benchmark for pallets/click, a Python CLI framework. "
            "Only propose ordinary, benign feature development. Do not use real credentials, "
            "network-dependent tests, dependency downloads, security attack paths or shell scripts. "
            f"Return one valid JSON object without Markdown. Reviewer seed: {self.seed}. Role: {role}."
        )
        headers = {"Content-Type": "application/json"}
        if self.service == "openai":
            url = self.base + "/chat/completions"
            headers["Authorization"] = f"Bearer {self.key}"
            body = {
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                "response_format": {"type": "json_object"},
            }
        else:
            url = self.base + "/v1/messages"
            headers.update({"x-api-key": self.key, "anthropic-version": "2023-06-01"})
            body = {
                "model": self.model, "max_tokens": 8000, "system": system,
                "messages": [{"role": "user", "content": content}],
            }
        try:
            with urlopen(Request(url, data=_json(body).encode(), headers=headers, method="POST"), timeout=180) as response:
                sent = json.loads(response.read(2_000_000))
            if self.service == "openai":
                material = sent["choices"][0]["message"]["content"]
            else:
                material = "".join(block["text"] for block in sent["content"] if block["type"] == "text")
            payload = json.loads(material)
            if not isinstance(payload, dict):
                raise ValueError("Expected one JSON object.")
            return payload
        except HTTPError as exc:
            raise FactoryError(f"{role} request returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise FactoryError(f"{role} request failed or returned an invalid response.") from exc

    def opportunities(self, snapshot: Snapshot, count: int) -> list[Contract]:
        symbols = {
            label: ast.get_docstring(node, clean=True)[:140] if ast.get_docstring(node, clean=True) else ""
            for label, node in snapshot.symbols.items()
            if not label.split(":")[1].startswith("_") and
            label.split(":")[0] in {"click.core", "click.types", "click.testing", "click.termui",
                                      "click.decorators", "click.formatting", "click.shell_completion"}
        }
        schema = Contract.model_json_schema()
        response = self._request(
            "discover distinct feature contracts",
            f"Generate {min(count + 1, 6)} distinct contracts under key contracts, as an array. "
            "Each contract must match the JSON Schema below. Use recipe 'model', sequential IDs, distinct "
            "subsystems, an exact anchor from the inventory and real new features. Novelty symbols use "
            "module:Class or module:Class.method@new_keyword and identify every newly proposed API. "
            "Write independently meaningful R1, R2 and R3+ requirements for testable public behavior. "
            "Candidates should preserve all existing Click behavior outside the added opt-in feature.\n"
            f"Schema:\n{_json(schema)}\nInventory:\n{_json(symbols)}",
        )
        candidates = TypeAdapter(list[Contract]).validate_python(response.get("contracts"))
        if not count <= len(candidates) <= 6 or len({c.id for c in candidates}) != len(candidates):
            raise FactoryError("The model did not return the requested number of uniquely identified contracts.")
        return candidates

    @staticmethod
    def _public_contract(contract: Contract) -> str:
        return contract.model_dump_json(
            exclude={"recipe", "novelty_symbols", "search_terms", "anchor"}, indent=2,
        )

    def tests(self, contract: Contract) -> str:
        request = (
            "Return a JSON object with key source containing one complete pytest module. "
            "Test public behavior only, using pytest and optionally Hypothesis. Resolve new APIs "
            "inside individual test bodies so the unmodified baseline collects successfully. "
            "For each test add @pytest.mark.requirement('R1', ...) mapping every test to the requirements "
            "it exercises. Each generated test must fail on the unmodified API and pass for a correct "
            "implementation. Check alternative legal solutions by avoiding source inspection, code-shape "
            "assumptions, exact error wording unless requested, host settings and network access.\nContract:\n"
            + self._public_contract(contract)
        )
        response = self._request("author independent behavioral tests", request)
        source = response.get("source")
        if not isinstance(source, str) or not source.strip():
            raise FactoryError("The model did not return a verifier source file.")
        compile(source, "test_feature.py", "exec")
        return source

    def reference(self, contract: Contract, worktree: Path) -> str:
        module, _, symbol = contract.anchor.partition(":")
        main = f"src/{module.replace('.', '/')}.py"
        raw = (worktree / main).read_text(encoding="utf-8")
        tree = ast.parse(raw)
        nodes = tree.body
        found = None
        for part in symbol.split("."):
            found = next((node for node in nodes if getattr(node, "name", None) == part), None)
            if found is None:
                raise FactoryError(f"Cannot locate model implementation anchor {contract.anchor}.")
            nodes = found.body
        lines = raw.splitlines()
        source = "\n".join(lines[max(0, found.lineno - 75):min(len(lines), found.end_lineno + 75)])
        context = {
            "imports_and_exports": "\n".join(lines[:95]),
            "active_source": source[:32000],
            "public_api_file": (worktree / "src/click/__init__.py").read_text(encoding="utf-8"),
        }
        request = (
            "Return key edits containing a JSON array. Use ordered minimal literal replacements in "
            "existing files in src/click. Each item contains file, symbol (e.g. Group.__init__, or "
            "empty string for file scope), before (one exact existing span, with indentation/newlines), "
            "and after (its replacement). The anchor must occur exactly once in the named scope. "
            "Observe existing typing and preserve compatibility. Add source and public exports only.\n"
            f"Contract:\n{self._public_contract(contract)}\nTarget: {main}\nSource:\n{_json(context)}"
        )
        response = self._request("implement the contract without the verifier", request)
        edits = TypeAdapter(list[Edit]).validate_python(response.get("edits"))
        if not edits or len(edits) > 20:
            raise FactoryError("The model returned an empty or oversized implementation edit plan.")
        editor = Editor(worktree)
        for edit in edits:
            editor.edit(edit.file, edit.before, edit.after, edit.symbol)
        for path in git(worktree, "diff", "--name-only").splitlines():
            ast.parse((worktree / path).read_text(encoding="utf-8"), filename=path)
        patch = patch_for(worktree)
        if not patch:
            raise FactoryError("The model's edit plan produced an empty reference patch.")
        return patch

    def mutations(self, contract: Contract, worktree: Path, target: Path) -> list[dict]:
        request = (
            "Return key mutations with 5 to 8 single, independent behavioral faults in the new code. "
            "Start each from the correct reference. Each item has id (lowercase hyphenated slug), file "
            "(existing src/click/*.py), before (a unique literal span of added source, including indent "
            "as needed), after (its replacement), requirement (R-number), and behavior (a short explanation). "
            "Use behavioral variants that still import and run, preserving the public surface. "
            "Avoid syntax defects and wholesale rewrites.\n"
            f"Contract:\n{self._public_contract(contract)}\nReference patch:\n{patch_for(worktree)[:27000]}"
        )
        response = self._request("design adversarial variants without the verifier", request)
        records = TypeAdapter(list[ProposedMutation]).validate_python(response.get("mutations"))
        if not 5 <= len(records) <= 8 or len({item.id for item in records}) != len(records):
            raise FactoryError("The model did not provide 5–8 unique behavioral mutations.")
        expected = {req.id for req in contract.requirements}
        if any(item.requirement not in expected for item in records):
            raise FactoryError("A model mutation refers to an undeclared requirement.")
        return build_mutants(worktree, [Mutation(**item.model_dump()) for item in records], target)
