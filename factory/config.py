from __future__ import annotations

import re
import tomllib

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import FactoryError, ROOT


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Repository(StrictModel):
    name: str
    url: str
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    release: str
    license: str
    upstream_branch: str
    image: str


class Policy(StrictModel):
    minimum_mutation_score: float = Field(ge=0, le=1)
    repetitions: int = Field(ge=3)
    maximum_workers: int = Field(ge=1)
    harbor_version: str = Field(pattern=r"^0\.25\.\d+$")


class Requirement(StrictModel):
    id: str = Field(pattern=r"^R[1-9][0-9]*$")
    text: str = Field(min_length=10)


class Contract(StrictModel):
    id: str = Field(pattern=r"^vf-[0-9]{3}-[a-z][a-z0-9-]+$")
    title: str
    subsystem: str
    difficulty: str
    anchor: str
    summary: str
    example: str
    requirements: tuple[Requirement, ...] = Field(min_length=3)
    novelty_symbols: tuple[str, ...] = Field(min_length=1)
    search_terms: tuple[str, ...] = Field(min_length=1)
    recipe: str = Field(pattern=r"^[a-z][a-z_]+$")

    @model_validator(mode="after")
    def require_unique_ids(self) -> Contract:
        ids = [item.id for item in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("Requirement IDs must be unique.")
        return self


def configuration(commit: str | None = None) -> tuple[Repository, Policy]:
    repository = Repository.model_validate(
        tomllib.loads((ROOT / "config/repository.toml").read_text(encoding="utf-8"))
    )
    policy = Policy.model_validate(
        tomllib.loads((ROOT / "config/quality_gates.toml").read_text(encoding="utf-8"))
    )
    if commit is not None and not re.fullmatch("[0-9a-f]{40}", commit):
        raise FactoryError("Pass a full, lowercase, 40-character Git commit.")
    if commit is not None and commit != repository.commit:
        raise FactoryError(f"The submission uses the configured release commit {repository.commit}.")
    return repository, policy
