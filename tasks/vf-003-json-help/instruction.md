# Versioned JSON command help

Provide an opt-in JSON help entry point with a stable, deliberate schema that tools can consume without evaluating application logic.

The checkout is at pallets/click release 8.5.0 (8b19813f2bfca99f1018a587a8cf54fc959f2e5d). Work in /app.

## Requirements

- **R1** Accept `add_help_json=False` on `click.Command` and its decorators. When enabled and unclaimed, `--help-json` eagerly prints a single JSON object and exits successfully without executing the command or resolving ordinary required options.
- **R2** Always emit `schema_version` (the integer `1`), `name` (the invoked command name), `help` (the declared help text or null), `parameters` (an array), and `commands` (an array). Include each declared visible parameter in declaration order with `kind` (`option` or `argument`), `name`, `type` (the Click type's name, with its class name as a fallback), `required`, `help` (text or null), and `flags` (primary and secondary option names, or an empty array for arguments).
- **R3** Exclude hidden options, hidden subcommands, automatically injected help flags, defaults and environment values from the JSON. Include visible immediate subcommands as objects containing `name` and `help`, sorted by registered name. A subcommand can opt into its own JSON help and reports the registered invocation name.
- **R4** Keep ordinary `--help` as text and list the JSON flag when it is active. If a declared option (including any secondary spelling) or the effective text help option already owns `--help-json`, keep that option's original behavior and do not inject a second flag.
- **R5** Do not change flag parsing when JSON help is disabled or run the JSON help action during resilient parsing. Help must remain serializable for unusual defaults and non-ASCII descriptions.

## Example

```python
@click.command(add_help_json=True)
# mycli --help-json
```

Put production changes in src/click. Keep the existing tests and pytest configuration intact. Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.
