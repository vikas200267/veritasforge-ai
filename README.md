# VeritasForge AI

VeritasForge generates feature-development benchmarks for AI coding systems. It analyzes a clean Pallets Click checkout, generates independent behavioral tests and reference patches, and publishes Harbor packages that pass the configured quality gates.

## Live demo

[Explore all five benchmarks](https://vikas200267.github.io/veritasforge-ai/#results) or [watch the two-minute walkthrough](https://vikas200267.github.io/veritasforge-ai/#walkthrough).

## Judge quick start

A fresh GitHub Actions run generated and accepted all five tasks, passed 1,991 upstream tests, and audited 30 Harbor trials. The workflow artifact includes the regenerated task packages, Harbor outputs, JUnit reports, and mutation results. [Run and downloadable evidence](https://github.com/vikas200267/veritasforge-ai/actions/runs/47313194000).

The offline audit of the committed packages runs with Python 3.12.

~~~bash
git clone https://github.com/vikas200267/veritasforge-ai.git
cd veritasforge-ai
python -m pip install -r requirements.lock
python -m factory audit evidence/verified-20261203-161532-8961/summary.json
~~~

Use the full generation command below to reproduce the results in Docker. The checked-in samples cover durations, option dependencies, JSON help, default dispatch, and ordered output capture. [Browse the sample packages](https://github.com/vikas200267/veritasforge-ai/tree/main/tasks).

## Run the factory

Install Python 3.12, Git, and Docker Engine or Docker Desktop with Linux containers. Keep Harbor in a separate Python environment so its dependencies stay independent of the factory's locked dependencies.

~~~bash
python -m pip install -r requirements.lock
python -m venv .harbor
.harbor/bin/python -m pip install "harbor==0.25.0"
git clone --no-checkout https://github.com/pallets/click.git repositories/click
git -C repositories/click checkout --detach 8b19813f2bfca99f1018a587a8cf54fc959f2e5d
python -m factory generate --repo ./repositories/click --commit 8b19813f2bfca99f1018a587a8cf54fc959f2e5d --count 5 --validate --mutation-test
~~~

On Windows PowerShell, use `.harbor/Scripts/python.exe` for the Harbor installation. In this workspace, the prepared factory interpreter is `.venv/Scripts/python.exe`. The CLI discovers `.harbor` automatically. Set `VERITASFORGE_HARBOR` to select another installed executable.

The first build downloads the digest-pinned Python base, Click's exact commit, and verifier dependencies. Docker and Harbor run trials without network access. Docker Desktop must be running before validation.

## Read the outputs

- `tasks/` contains the accepted Harbor packages. Each includes the public task, baseline Dockerfile, reference patch, verifier, and SWE-bench-style manifests.
- `evidence/<run-id>/report.html` and `summary.json` show the per-task quality gates and measurements. Trial directories include Harbor results, rewards, JUnit XML, and verifier logs.
- `rejected_tasks/` holds packages that reached validation and failed a gate. The run summary also records rejected specifications and infrastructure errors.
- `docs/technical-explanation.md` describes the design, reproducibility assumptions, and observed failure cases.

`python -m factory inspect` prints the detected opportunities and checks the latest upstream main. Omit `--validate` to generate Docker-collected drafts. Use `--output <directory>` to write a separate reproduction bundle. If a named package already exists, the factory preserves it and writes the new package under its run ID.

## Audit a completed run offline

~~~bash
python -m factory audit evidence/verified-20261203-161532-8961/summary.json
~~~

The audit checks every accepted package against its SHA-256 manifest and the package digest recorded in each Harbor trial lock. It verifies the NOP and Oracle repetitions across Harbor results, verifier rewards and JUnit counts. It prints per-task JSON and exits with a nonzero status on a mismatch. Use `--output <directory>` to locate the task packages when the evidence directory has been moved. Docker and Harbor are only required to produce fresh evidence.

## Verify one task directly

~~~bash
harbor run -p tasks/vf-001-duration-type -a nop -k 1 -o evidence/direct-nop --no-delete -y
harbor run -p tasks/vf-001-duration-type -a oracle -k 1 -o evidence/direct-oracle --no-delete -y
~~~

The verifier gives zero when a required upstream test fails. Otherwise, it awards the fraction of feature tests that pass. Infrastructure errors produce an invalid trial with no reward and a verifier diagnostic. The baseline and published solution should score 0.0 and 1.0 respectively on each clean repeat.

The factory retries a Harbor process or environment startup timeout once in a fresh log directory. The evidence retains the original attempt alongside the retry.

## Generation modes

The seeded mode reproduces five reviewed feature contracts without an API key. It resolves AST anchors, applies source edits in detached Git worktrees, and synthesizes independent input cases with a reproducible seed. Use `--seed` to vary generated cases.

Use `--provider openai` or `--provider anthropic` to request novel contracts and generate new verifier, reference and mutation drafts with independent requests. Export `VERITASFORGE_MODEL` and the corresponding API key in the shell. The verifier generator receives the public contract. The reference generator receives the contract and anchored public source. Selected tasks still have to pass the same Docker and Harbor gates.

Provider credentials are read from the environment and remain outside the evaluation containers. See `.env.example` for variable names.
