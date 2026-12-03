# Default routing after group options

Let a non-chained group dispatch to a named subcommand when parsing leaves no explicit command, so a CLI can provide a natural default action.

The checkout is at pallets/click release 8.5.0 (8b19813f2bfca99f1018a587a8cf54fc959f2e5d). Work in /app.

## Requirements

- **R1** Accept `default_command=None` on `click.Group` and `@click.group`. With a configured nonempty registered name, route to that subcommand when no explicit command remains, including when the invocation contains only group-level options. Run the group callback and selected command exactly once through normal Click dispatch.
- **R2** Explicit subcommands always win. Unknown explicit tokens still produce an unknown-command usage error. A configured default that is absent is a usage error, identified by name, before the group callback runs.
- **R3** Keep the ordinary text help option and the meaning of an explicitly configured `no_args_is_help=True`: a tokenless invocation uses normal no-args help. If `no_args_is_help` is unset, a configured default takes precedence even when `invoke_without_command=True`.
- **R4** Apply defaults at each nested group independently. Preserve context and `default_map`, set `ctx.invoked_subcommand` to the selected name in the group callback, and show the command token as optional in generated usage unless a custom command metavar was supplied.
- **R5** Reject `chain=True` combined with a default and reject an empty string as a default with `ValueError`. Do not route a synthetic default during resilient parsing. Preserve group behavior when the default is unset.

## Example

```python
@click.group(default_command="status")
# tool and tool --verbose run status; tool sync runs sync.
```

Put production changes in src/click. Keep the existing tests and pytest configuration intact. Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.
