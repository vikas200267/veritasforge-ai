from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

from .common import FactoryError, digest, write_text
from .recipes import CORE, TESTING, TYPES, Mutation, generate_mutation, mutation_metadata


def build_mutants(root: Path, mutations: Iterable[Mutation], target: Path) -> list[dict]:
    records = []
    for item in mutations:
        record = mutation_metadata(item)
        try:
            source = (root / item.file).read_text(encoding="utf-8")
            before = ast.dump(ast.parse(source))
            if source.count(item.before) != 1:
                raise FactoryError(f"Mutation anchor {item.id} is absent or ambiguous.")
            changed = source.replace(item.before, item.after, 1)
            after = ast.dump(ast.parse(changed))
            patch = generate_mutation(root, item)
            if not patch:
                raise FactoryError(f"Mutation {item.id} did not produce a patch.")
            patch_path = target / f"{item.id}.patch"
            write_text(patch_path, patch)
            record.update({"patch": patch_path.name, "sha256": digest(patch.encode()),
                           "equivalent": before == after})
        except (FactoryError, SyntaxError, OSError) as exc:
            record.update({"status": "invalid", "error": str(exc)})
        records.append(record)
    return records


MUTATIONS: dict[str, tuple[Mutation, ...]] = {
    "duration": (
        Mutation("minute-scale", TYPES, "sign * int(amount) for unit, amount",
                 'sign * int(amount) * (2 if unit == "minutes" else 1) for unit, amount',
                 "R1", "Count one minute as two minutes."),
        Mutation("forget-hours", TYPES, "if amount is not None\n",
                 'if amount is not None and unit != "hours"\n', "R1", "Drop hours from a compound."),
        Mutation("accept-trailing-junk", TYPES, "self._parts.fullmatch(digits)", "self._parts.match(digits)",
                 "R2", "Accept a valid prefix followed by an invalid suffix."),
        Mutation("allow-negative-zero", TYPES, "or (negative and not self.allow_negative)", "",
                 "R3", "Permit the explicit negative spelling of zero by default."),
        Mutation("lose-negative-sign", TYPES, "sign = -1 if negative else 1", "sign = 1",
                 "R3", "Turn signed compounds into positive durations."),
        Mutation("exclusive-minimum", TYPES, "duration < self.minimum", "duration <= self.minimum",
                 "R4", "Exclude the configured minimum itself."),
        Mutation("ignore-maximum", TYPES, "if self.maximum is not None and duration > self.maximum:",
                 "if False:", "R4", "Ignore an upper bound."),
        Mutation("coerce-return-type", TYPES, "        return duration\n",
                 "        return duration.total_seconds()\n", "R5", "Return a number instead of a timedelta."),
        Mutation("equivalence-control", TYPES, "    name = \"duration\"\n",
                 "    name = \"duration\"  # parameter type name\n", "R1",
                 "Change a comment without changing the parsed Python AST."),
    ),
    "option_rules": (
        Mutation("allow-conflicts", CORE, 'rule.kind == "exclusive" and len(selected) > 1',
                 'rule.kind == "exclusive" and len(selected) > 2', "R2", "Allow two exclusive options."),
        Mutation("reverse-dependency", CORE, "rule.names[0] in active and rule.names[1] not in active",
                 "rule.names[1] in active and rule.names[0] not in active", "R2", "Reverse the dependency edge."),
        Mutation("allow-empty-selection", CORE, 'if rule.kind == "at_least_one" and not selected:',
                 'if rule.kind == "at_least_one" and len(selected) > 1:', "R2", "Permit a required group to be empty."),
        Mutation("ignore-environment", CORE, "ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.PROMPT,",
                 "ParameterSource.COMMANDLINE, ParameterSource.PROMPT,", "R3", "Ignore environment-sourced options."),
        Mutation("count-default-map", CORE, "ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.PROMPT,",
                 "ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT, ParameterSource.PROMPT, ParameterSource.DEFAULT_MAP,",
                 "R3", "Count default-map values as supplied options."),
        Mutation("ignore-negative-flag", CORE,
                 'name for name in options\n            if name is not None and ctx.get_parameter_source(name) in (',
                 'name for name in options\n            if name is not None and ctx.params.get(name) and ctx.get_parameter_source(name) in (',
                 "R3", "Treat an explicit false flag as absent."),
        Mutation("skip-unknown-option", CORE, "            if unknown:\n                raise ValueError(f\"Unknown option names",
                 "            if False:\n                raise ValueError(f\"Unknown option names", "R4", "Allow invalid option names."),
        Mutation("validate-in-resilient-parsing", CORE, "if self.option_rules and not ctx.resilient_parsing:",
                 "if self.option_rules:", "R5", "Apply the rules in resilient parsing mode."),
    ),
    "json_help": (
        Mutation("remove-eager-help", CORE, '[name, "_click_help_json"], is_flag=True, is_eager=True,',
                 '[name, "_click_help_json"], is_flag=True, is_eager=False,',
                 "R1", "Parse required parameters before JSON help."),
        Mutation("schema-version", CORE, '"schema_version": 1,', '"schema_version": 2,',
                 "R2", "Emit a different version integer."),
        Mutation("lose-secondary-flags", CORE, "[*param.opts, *param.secondary_opts] if is_option",
                 "[*param.opts] if is_option", "R2", "Omit secondary spellings."),
        Mutation("show-hidden-option", CORE, '        parameters = []\n        for param in self.params:\n'
                 '            if isinstance(param, Option) and param.hidden:',
                 '        parameters = []\n        for param in self.params:\n            if False:',
                 "R3", "Show hidden options in JSON."),
        Mutation("show-hidden-command", CORE,
                 'if command is not None and not command.hidden:\n                    commands.append({"name": name',
                 'if command is not None:\n                    commands.append({"name": name',
                 "R3", "Include a hidden child."),
        Mutation("ignore-registered-alias", CORE, '"name": ctx.info_name or self.name,',
                 '"name": self.name,', "R3", "Report an internal name in place of the registered name."),
        Mutation("discard-secondary-owner", CORE,
                 "if any(name in (*param.opts, *param.secondary_opts) for param in existing):",
                 "if any(name in param.opts for param in existing):",
                 "R4", "Replace a declared secondary option."),
        Mutation("ignore-opt-in", CORE, "        if not self.add_help_json:\n            return None\n",
                 "        if False:\n            return None\n", "R5", "Enable JSON help even when it is disabled."),
    ),
    "default_command": (
        Mutation("only-empty-argv", CORE, "        rest = super().parse_args(ctx, args)\n"
                 "        if not rest and self.default_command is not None and not ctx.resilient_parsing:",
                 "        had_args = bool(args)\n        rest = super().parse_args(ctx, args)\n"
                 "        if not had_args and not rest and self.default_command is not None and not ctx.resilient_parsing:",
                 "R1", "Skip routing when group-level flags were supplied."),
        Mutation("override-explicit-command", CORE, "if not rest and self.default_command is not None and not ctx.resilient_parsing:",
                 "if self.default_command is not None and not ctx.resilient_parsing:",
                 "R2", "Route to the default even when a command was named."),
        Mutation("ignore-no-args-help", CORE, "self.no_args_is_help = no_args_is_help\n        self.invoke_without_command",
                 "self.no_args_is_help = no_args_is_help and default_command is None\n        self.invoke_without_command",
                 "R3", "Bypass an explicitly requested no-args help."),
        Mutation("drop-default-on-group-only-mode", CORE, "if not rest and self.default_command is not None and not ctx.resilient_parsing:",
                 "if not rest and self.default_command is not None and not self.invoke_without_command and not ctx.resilient_parsing:",
                 "R3", "Let group-only mode swallow a configured default."),
        Mutation("required-metavar", CORE, "elif invoke_without_command or default_command is not None:",
                 "elif invoke_without_command:", "R4", "Present the optional command token as mandatory."),
        Mutation("permit-chain-default", CORE, "if default_command == '' or (default_command is not None and chain):",
                 "if default_command == '':", "R5", "Accept defaults with chained groups."),
        Mutation("route-while-resilient", CORE, "if not rest and self.default_command is not None and not ctx.resilient_parsing:",
                 "if not rest and self.default_command is not None:", "R5", "Inject a default into resilient parsing."),
    ),
    "output_events": (
        Mutation("drop-write-through", TESTING, '            name="<stdout>",\n            mode="w",\n'
                 '            write_through=self.capture_events,',
                 '            name="<stdout>",\n            mode="w",\n            write_through=False,',
                 "R2", "Buffer stdout writes and lose the write boundaries."),
        Mutation("swap-stream-label", TESTING, 'self.stderr = BytesIOCopy(copy_to=self.output, stream="stderr")',
                 'self.stderr = BytesIOCopy(copy_to=self.output, stream="stdout")', "R2", "Mislabel stderr writes."),
        Mutation("record-empty-writes", TESTING, "if written and isinstance(self.copy_to, _EventBuffer):",
                 "if isinstance(self.copy_to, _EventBuffer):", "R2", "Create events for empty writes."),
        Mutation("decode-then-encode-bytes", TESTING, "events.append((self._stream, bytes(b)))",
                 'events.append((self._stream, bytes(b).decode("utf-8", "replace").encode("utf-8")))',
                 "R2", "Replace non-UTF-8 bytes."),
        Mutation("reverse-event-list", TESTING, "tuple(mixed.events) if isinstance(mixed, _EventBuffer)",
                 "tuple(reversed(mixed.events)) if isinstance(mixed, _EventBuffer)", "R3", "Reverse chronological order."),
        Mutation("discard-events-on-error", TESTING, "            output_events=events,\n",
                 "            output_events=events if exit_code == 0 else (),\n", "R4", "Drop events from failed invocations."),
        Mutation("allow-fd", TESTING, 'if capture_events and capture == "fd":',
                 "if False:", "R5", "Permit event capture in file descriptor mode."),
    ),
}
