from pathlib import Path

import pytest

from factory.config import configuration
from factory.orchestrator import contracts
from factory.packager import manifests, package
from factory.quality import acceptable, harbor_gates, mutation_score
from factory.test_generator import generate_tests


def test_seeded_factory_yields_five_independent_contracts():
    config, _ = configuration()
    specs = contracts()
    assert len({spec.subsystem for spec in specs}) == 5
    assert len(config.commit) == 40
    for spec in specs:
        same = generate_tests(spec, 12)
        assert same == generate_tests(spec, 12)
        assert spec.id.startswith("vf-")
        for requirement in spec.requirements:
            assert f'"{requirement.id}"' in same


def test_package_separates_environment_reference_and_verifier(tmp_path: Path):
    config, _ = configuration()
    spec = contracts()[0]
    path = tmp_path / spec.id
    package(path, config, spec, "def test_one(): pass\n", "synthetic patch for packaging")
    manifests(path, ["tests/test_feature.py::test_one"], ["app/tests/test_types.py::test_example"])
    assert {item.name for item in (path / "environment").iterdir()} == {
        "Dockerfile", "verifier-requirements.txt",
    }
    assert config.commit in (path / "environment/Dockerfile").read_text()
    assert config.commit in (path / "task.toml").read_text()
    assert (path / "tests/pass_to_pass.json").is_file()
    assert (path / "solution/reference.patch").is_file()
    assert (path / "tests/test.sh").read_bytes().endswith(b"\n")
    assert b"\r\n" not in (path / "solution/solve.sh").read_bytes()


def test_mutation_score_excludes_equivalent_and_infrastructure_cases():
    values = ["killed", "killed", "survived", "equivalent", "invalid"]
    assert mutation_score([{"status": key} for key in values]) == {
        "counts": {"killed": 2, "survived": 1, "equivalent": 1, "invalid": 1},
        "eligible": 3, "score": 2 / 3,
    }
    assert mutation_score([{"status": "equivalent"}])["score"] is None


@pytest.mark.parametrize("regressions_ok", [False, True])
def test_zero_reward_cannot_mask_a_regression_failure(regressions_ok):
    gates = {}
    trials = [
        {
            "agent": agent, "repeat": repeat, "reward": 0.0 if agent == "nop" else 1.0,
            "evaluation": {"regression": {"ok": regressions_ok},
                           "feature": {"failed": 1 if agent == "nop" else 0}},
        }
        for repeat in range(1, 4)
        for agent in ("nop", "oracle")
    ]
    harbor_gates(gates, trials, 3, 1)
    assert gates["G04"]["passed"] is regressions_ok
    assert gates["G06"]["passed"] is regressions_ok
    assert gates["G08"]["passed"] is regressions_ok
    assert not acceptable(gates)


def test_missing_run_does_not_count_as_repeatability():
    gates = {}
    harbor_gates(gates, [], 3, 1)
    assert not gates["G04"]["passed"]
    assert not gates["G05"]["passed"]
    assert not gates["G08"]["passed"]
