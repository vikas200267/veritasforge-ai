# Source-aware option dependency rules

Let CLI authors declare option dependencies on a Click command and enforce them consistently across literal flags, environment values, and prompts.

The checkout is at pallets/click release 8.5.0 (8b19813f2bfca99f1018a587a8cf54fc959f2e5d). Work in /app.

## Requirements

- **R1** Export `click.OptionRule` with constructors `exclusive(*names)`, `requires(option, dependency)` and `at_least_one(*names)`. Accept an optional `option_rules` sequence on `click.Command`, including the `@click.command` and `@click.group` decorators. Names are exposed option parameter names, such as `region` for `--region`.
- **R2** An exclusive rule allows zero or one active option, a requires rule needs its dependency whenever its trigger is active, and an at-least-one rule needs one or more active options. Evaluate all configured rules in order, reporting the first violation as a usage error that identifies the implicated option names.
- **R3** Command-line, environment and prompt sources activate options even when the parsed value is false. Ordinary defaults and `default_map` values never activate options.
- **R4** Reject empty groups, duplicate member names, non-string or empty names, and references to arguments, non-exposed options or undeclared names with `ValueError` when the invalid configuration is used.
- **R5** Run validation after parameter parsing and before any command callback. Eager help still succeeds and resilient parsing skips these rules. Group rules validate the group before a subcommand runs. No rules are applied when no rules were configured.

## Example

```python
@click.command(option_rules=[
    click.OptionRule.exclusive("local", "remote"),
    click.OptionRule.requires("remote", "region"),
    click.OptionRule.at_least_one("local", "remote"),
])
```

Put production changes in src/click. Keep the existing tests and pytest configuration intact. Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.
