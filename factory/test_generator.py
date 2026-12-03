from __future__ import annotations

from itertools import product
import random

from .common import FactoryError, ROOT
from .config import Contract


def generate_tests(contract: Contract, seed: int) -> str:
    """Synthesize input cases from the public behavior, without reading a patch."""
    source = (ROOT / "templates/behavior" / f"{contract.recipe}.py.txt").read_text(encoding="utf-8")
    rng = random.Random(f"{seed}:{contract.id}")

    if contract.recipe == "duration":
        cases = [("0s", 0), ("03s", 3), ("30s", 30), ("5m", 300), ("1d", 86400), ("2h30m", 9000)]
        for hours, minutes, seconds in product((1, 7), (0, 61), (1, 59)):
            cases.append((f"{hours}h{minutes}m{seconds}s", hours * 3600 + minutes * 60 + seconds))
        rng.shuffle(cases)
        value = source.replace("@DURATION_CASES@", repr(cases))
    elif contract.recipe == "option_rules":
        cases = []
        for local, remote, region in product((False, True), repeat=3):
            args = (["--local"] if local else []) + (["--remote"] if remote else [])
            args += ["--region", "asia"] if region else []
            if local and remote:
                names, omit = ("local", "remote"), ("region",)
            elif remote and not region:
                names, omit = ("remote", "region"), ("local",)
            elif not (local or remote):
                names, omit = ("remote", "local"), ()
            else:
                names, omit = (), ()
            cases.append((args, 2 if names else 0, names, omit))
        cases.extend([
            (["--no-remote"], 2, ("remote", "region"), ()),
            (["--no-remote", "--region", "north"], 0, (), ()),
        ])
        rng.shuffle(cases)
        value = source.replace("@OPTION_CASES@", repr(cases))
    elif contract.recipe == "json_help":
        names = [f"{rng.choice(('alpha', 'beta', 'delta'))}-{i}" for i in range(3)]
        value = source.replace("@HELP_NAMES@", repr(names))
    elif contract.recipe == "default_command":
        cases = []
        for verbose, choice in product((False, True), (None, "status", "sync")):
            args = (["--verbose"] if verbose else []) + ([choice] if choice is not None else [])
            cases.append((args, choice or "status", verbose))
        rng.shuffle(cases)
        value = source.replace("@ROUTING_CASES@", repr(cases))
    elif contract.recipe == "output_events":
        stdout, stderr = "stdout", "stderr"
        cases = [
            [(stdout, "a"), (stderr, "é"), (stdout, b"\xff"), (stderr, ""), (stdout, "b")],
            [(stderr, b"\xff"), (stderr, "one"), (stderr, "two"), (stdout, b"\x00")],
        ]
        for _ in range(3):
            cases.append([
                (rng.choice((stdout, stderr)), rng.choice(("é", "ok\n", b"\x00", b"\x98")))
                for _ in range(5)
            ])
        value = source.replace("@EVENT_CASES@", repr(cases))
    else:
        raise FactoryError(f"No independent test strategy covers {contract.recipe}.")
    compile(value, "test_feature.py", "exec")
    return value
