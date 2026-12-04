# VeritasForge AI technical explanation

## Benchmark scope

VeritasForge targets Track 1 of the Innodata AI Hackathon. The baseline is the clean Click 8.5.0 release at `8b19813f2bfca99f1018a587a8cf54fc959f2e5d`. The repository and task metadata use the BSD-3-Clause license. The factory checks out that exact commit inside the container and requires Click's standard pytest suite to pass before task verification. The baseline excludes Click's separate stress suite, matching the upstream default pytest configuration. The recorded JUnit includes expected skips and expected failures.

The five feature contracts cover duration parsing, option dependencies, JSON help, default dispatch, and output capture. Each changes a different behavior. The initial Click release and the Harbor execution contract are public. [Click 8.5.0 release commit](https://github.com/pallets/click/commit/8b19813f2bfca99f1018a587a8cf54fc959f2e5d), [Harbor 0.25.0](https://pypi.org/project/harbor/0.25.0/)

The clean GitHub Actions replay regenerated all five tasks, ran all 30 Harbor trials, and audited the resulting packages and trial locks. The recorded agent scores are NOP and Oracle validation controls. [Fresh run and evidence artifact](https://github.com/vikas200267/veritasforge-ai/actions/runs/47313194000).

## Generation

1. The analyzer builds a Python AST index of Click's source and a NetworkX import graph. It finds candidate API anchors and records dependent modules.
2. The novelty gate checks proposed APIs against the pinned checkout and current upstream main. The included upstream review records related issue and extension evidence. At publication, structural similarity and subsystem checks compare each validated candidate with the tasks already selected. A failed candidate leaves room for another candidate in its subsystem.
3. The default backend resolves reviewed feature contracts against the repository. It compiles public requirements into instructions and uses independent behavior templates to expand input cases. A separate production recipe emits a patch from a detached worktree. Every result is generated from source and recipes during a run.
4. The optional model backend asks an OpenAI-compatible or Anthropic endpoint for contracts, then makes separate requests for executable tests, anchored production edits and targeted mutant proposals. It validates the generated structures with Pydantic before packaging. OpenAI Codex helped author the factory and reviewed seed recipes. The sample run used the seeded backend. The hosted-provider paths were outside the evidence run. [OpenAI Chat Completions API](https://platform.openai.com/docs/api-reference/chat/create), [Anthropic Messages API](https://docs.anthropic.com/en/api/messages)
5. The packager collects exact pytest node IDs inside Docker and maps each feature case to named requirements. The pass-to-pass manifest contains the original passing node IDs. The grader also executes the rest of the configured original suite to check for newly failing tests.

## Validation and release

Harbor injects the verifier after the agent phase. The task's image context contains only the baseline Dockerfile and pinned verifier dependencies. A separate inspection checks for a pristine Git checkout and confirms the verifier and reference directories are absent from the image. Trials use Docker networking disabled.

The verifier runs upstream and feature tests in independent Python subprocesses. It checks that the original tests and pytest configuration still match the pinned checkout. The test results must match the feature manifest. Regression failures force reward 0. Successful regression runs use the fraction of passing feature cases. An interrupted collection, missing manifest, or environment failure yields a null evaluation and a retained diagnostic.

The quality controller checks twelve gates. It verifies the baseline, novelty, requirement coverage, NOP reward, Oracle reward, regressions, mutation resistance, repeatability, environment isolation, task diversity, environment stability and provenance. A published package needs three clean NOP and three clean Oracle trials with identical corresponding outcomes.

The provenance gate recomputes package hashes and matches the package digest against every Harbor trial lock. It cross-checks the recorded rewards, verifier summaries, and JUnit counts before accepting the package. The `factory audit` command runs the same checks on a saved run without Docker. Harbor process and environment startup timeouts get one fresh attempt, with logs kept for both attempts.

Mutation operators target distinct requirement failures such as a doubled minute, an ignored environment source, a leaked hidden option and dropped stderr boundaries. The mutation denominator contains executable, non-equivalent variants. A comment-only variant provides an AST-equivalent control. The evidence records equivalent and invalid variants alongside killed and surviving ones. A mutation gate requires at least 90% killed, and any invalid execution blocks acceptance through the environment gate.

## Known limitations

Novelty checks compare defining source symbols and keywords against current main and record the reviewed related material. Unrecognized implementations with different APIs can require human review. The seeded run uses reviewed feature families. The live model mode can propose additions beyond that catalog, with validation required to publish.

Harbor's same-container verifier model provides phase isolation for test and solution visibility. This configuration is designed for evaluating ordinary feature development. Each trial requires the actual benchmark package and a Linux Docker environment. The upstream Docker image is digest-pinned and the Python test stack is version-pinned. The Debian package repository supplies the `less` binary required by Click's unchanged pager tests.

## Failure cases observed during development

An exploratory run that explicitly included Click's 31,000 stress cases exceeded the verifier time budget. The task environments use the release's standard pytest invocation. The first standard Docker run found 24 pager failures because the base lacked `less`. Installing the pager resolved that dependency. Early checks also found three ambiguous mutation anchors, which were narrowed to unique code spans.

The first default-routing mutation survived because it inspected a list whose contents Click had already consumed. The revised variant checks whether any tokens were supplied before the parser runs. The flag-only cases can then distinguish it from the reference.

The first option-rules and JSON-help references passed their feature checks and failed Click's light-import regression. Option rules now use a plain class and JSON serialization imports its dependency in the option callback. Harbor recorded the failing and repaired Oracle outcomes. A transient Docker timeout for durations triggered a fresh rerun. The consolidated report retains the source run IDs and the initial failure logs.
