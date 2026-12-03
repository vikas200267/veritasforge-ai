from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
import textwrap

from .common import FactoryError, ROOT, git, write_text

CORE = "src/click/core.py"
TYPES = "src/click/types.py"
TESTING = "src/click/testing.py"
API = "src/click/__init__.py"
SNIPPETS = ROOT / "templates/reference"


class Editor:
    """Apply narrow source edits at named AST anchors in a detached worktree."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def edit(self, path: str, before: str, after: str, symbol: str = "") -> None:
        target = self.root / path
        source = target.read_text(encoding="utf-8")
        start, end = self._range(source, path, symbol)
        body = source[start:end]
        if body.count(before) != 1:
            raise FactoryError(f"Expected one edit anchor in {path} {symbol}: {before.strip()!r}")
        write_text(target, source[:start] + body.replace(before, after, 1) + source[end:])

    def insert_before(self, path: str, symbol: str, snippet: str) -> None:
        source = (self.root / path).read_text(encoding="utf-8")
        start, _ = self._range(source, path, symbol)
        indent = source[start:].splitlines()[0]
        padding = indent[:len(indent) - len(indent.lstrip())]
        content = textwrap.indent((SNIPPETS / snippet).read_text(encoding="utf-8").rstrip(), padding)
        write_text(self.root / path, source[:start] + content + "\n\n" + source[start:])

    @staticmethod
    def _range(source: str, path: str, symbol: str) -> tuple[int, int]:
        if not symbol:
            return 0, len(source)
        node = ast.parse(source, filename=path)
        for name in symbol.split("."):
            members = getattr(node, "body", [])
            matches = [item for item in members if getattr(item, "name", None) == name]
            if len(matches) != 1:
                raise FactoryError(f"Missing unique AST anchor {symbol} in {path}.")
            node = matches[0]
        first = min([node.lineno, *(item.lineno for item in getattr(node, "decorator_list", []))])
        lines = source.splitlines(keepends=True)
        return sum(map(len, lines[:first - 1])), sum(map(len, lines[:node.end_lineno]))


@dataclass(frozen=True)
class Mutation:
    id: str
    file: str
    before: str
    after: str
    requirement: str
    behavior: str


def duration(editor: Editor) -> None:
    editor.edit(TYPES, "import os\n", "import os\nimport re\n")
    editor.edit(TYPES, "from datetime import datetime\n", "from datetime import datetime\nfrom datetime import timedelta\n")
    editor.insert_before(TYPES, "_NumberParamTypeBase", "duration.py.txt")
    editor.edit(API, "from .types import DateTime as DateTime\n",
                "from .types import DateTime as DateTime\nfrom .types import Duration as Duration\n")


def option_rules(editor: Editor) -> None:
    editor.insert_before(CORE, "Command", "option_rule.py.txt")
    editor.edit(CORE, "        deprecated: bool | str = False,\n",
                "        deprecated: bool | str = False,\n"
                "        *,\n        option_rules: cabc.Sequence[OptionRule] | None = None,\n", "Command.__init__")
    editor.edit(CORE, "        self.deprecated = deprecated\n",
                "        self.deprecated = deprecated\n        self.option_rules = tuple(option_rules or ())\n",
                "Command.__init__")
    editor.insert_before(CORE, "Command.invoke", "validate_options.py.txt")
    editor.edit(CORE, "        ctx.args = args\n",
                "        if self.option_rules and not ctx.resilient_parsing:\n"
                "            self._validate_option_rules(ctx)\n\n        ctx.args = args\n",
                "Command.parse_args")
    editor.edit(API, "from .core import Option as Option\n",
                "from .core import Option as Option\nfrom .core import OptionRule as OptionRule\n")


def json_help(editor: Editor) -> None:
    editor.edit(CORE, "        deprecated: bool | str = False,\n",
                "        deprecated: bool | str = False,\n        *,\n        add_help_json: bool = False,\n",
                "Command.__init__")
    editor.edit(CORE, "        self._help_option = None\n",
                "        self._help_option = None\n        self.add_help_json = add_help_json\n"
                "        self._help_json_option: Option | None = None\n", "Command.__init__")
    editor.insert_before(CORE, "Command.make_parser", "json_help.py.txt")
    editor.edit(CORE, "        return params\n",
                "        json_help = self._get_json_help_option(ctx, help_option)\n"
                "        if json_help is not None:\n            return [*params, json_help]\n"
                "        return params\n", "Command.get_params")


def default_command(editor: Editor) -> None:
    editor.edit(CORE, "        **kwargs: t.Any,\n",
                "        *,\n        default_command: str | None = None,\n        **kwargs: t.Any,\n", "Group.__init__")
    editor.edit(CORE, "        if no_args_is_help is None:\n            no_args_is_help = not invoke_without_command\n",
                "        if default_command == '' or (default_command is not None and chain):\n"
                "            raise ValueError('A default command requires a nonempty name and a non-chained group.')\n"
                "        self.default_command = default_command\n\n"
                "        if no_args_is_help is None:\n"
                "            no_args_is_help = not invoke_without_command and default_command is None\n", "Group.__init__")
    editor.edit(CORE, '            elif invoke_without_command:\n                subcommand_metavar = "[COMMAND] [ARGS]..."\n',
                '            elif invoke_without_command or default_command is not None:\n'
                '                subcommand_metavar = "[COMMAND] [ARGS]..."\n', "Group.__init__")
    editor.edit(CORE, "        rest = super().parse_args(ctx, args)\n",
                "        rest = super().parse_args(ctx, args)\n"
                "        if not rest and self.default_command is not None and not ctx.resilient_parsing:\n"
                "            rest = [self.default_command]\n", "Group.parse_args")


def output_events(editor: Editor) -> None:
    editor.insert_before(TESTING, "BytesIOCopy", "event_buffer.py.txt")
    editor.edit(TESTING, "    def __init__(self, copy_to: io.BytesIO) -> None:\n"
                "        super().__init__()\n        self.copy_to = copy_to\n",
                "    def __init__(self, copy_to: io.BytesIO, stream: str = '') -> None:\n"
                "        super().__init__()\n        self.copy_to = copy_to\n        self._stream = stream\n", "BytesIOCopy")
    editor.edit(TESTING, "        return super().write(b)\n",
                "        written = super().write(b)\n"
                "        if written and isinstance(self.copy_to, _EventBuffer):\n"
                "            self.copy_to.events.append((self._stream, bytes(b)))\n"
                "        return written\n", "BytesIOCopy.write")
    editor.edit(TESTING, "    def __init__(self) -> None:\n        self.output = io.BytesIO()\n"
                "        self.stdout = BytesIOCopy(copy_to=self.output)\n"
                "        self.stderr = BytesIOCopy(copy_to=self.output)\n",
                "    def __init__(self, capture_events: bool = False) -> None:\n"
                "        self.output = _EventBuffer() if capture_events else io.BytesIO()\n"
                '        self.stdout = BytesIOCopy(copy_to=self.output, stream="stdout")\n'
                '        self.stderr = BytesIOCopy(copy_to=self.output, stream="stderr")\n', "StreamMixer")
    editor.edit(TESTING, "        exc_info: ExceptionInfo | None = None,\n",
                "        exc_info: ExceptionInfo | None = None,\n"
                "        *,\n        output_events: tuple[tuple[str, bytes], ...] = (),\n", "Result.__init__")
    editor.edit(TESTING, "        self.exc_info = exc_info\n",
                "        self.exc_info = exc_info\n        self.output_events = output_events\n", "Result.__init__")
    editor.edit(TESTING, '        capture: CaptureMode = "sys",\n',
                '        capture: CaptureMode = "sys",\n        *,\n        capture_events: bool = False,\n',
                "CliRunner.__init__")
    editor.edit(TESTING, '        if capture == "fd" and sys.platform == "win32":\n',
                '        if capture_events and capture == "fd":\n'
                '            raise ValueError("capture_events only supports sys capture.")\n'
                '        if capture == "fd" and sys.platform == "win32":\n', "CliRunner.__init__")
    editor.edit(TESTING, "        self.capture = capture\n",
                "        self.capture = capture\n        self.capture_events = capture_events\n", "CliRunner.__init__")
    editor.edit(TESTING, "        stream_mixer = StreamMixer()\n",
                "        stream_mixer = StreamMixer(self.capture_events)\n", "CliRunner.isolation")
    for stream in ("stdout", "stderr"):
        marker = f'            name="<{stream}>",\n            mode="w",\n'
        editor.edit(TESTING, marker, marker + "            write_through=self.capture_events,\n", "CliRunner.isolation")
    editor.edit(TESTING, "                output = outstreams[2].getvalue()\n",
                "                output = outstreams[2].getvalue()\n"
                "                mixed = outstreams[2]\n"
                "                events = tuple(mixed.events) if isinstance(mixed, _EventBuffer) else ()\n",
                "CliRunner.invoke")
    marker = "            exc_info=exc_info,  # type: ignore\n"
    editor.edit(TESTING, marker, marker + "            output_events=events,\n", "CliRunner.invoke")


RECIPES: dict[str, Callable[[Editor], None]] = {
    recipe.__name__: recipe for recipe in (duration, option_rules, json_help, default_command, output_events)
}


def patch_for(repo: Path) -> str:
    return git(repo, "diff", "--binary", "--no-ext-diff", "--", "src/click")


def generate_reference(root: Path, recipe: str) -> str:
    RECIPES[recipe](Editor(root))
    patch = patch_for(root)
    if not patch:
        raise FactoryError(f"The {recipe} recipe did not change production source.")
    for path in git(root, "diff", "--name-only").splitlines():
        ast.parse((root / path).read_text(encoding="utf-8"), filename=path)
    return patch


def generate_mutation(root: Path, mutation: Mutation) -> str:
    path = root / mutation.file
    original = path.read_text(encoding="utf-8")
    try:
        Editor(root).edit(mutation.file, mutation.before, mutation.after)
        return patch_for(root)
    finally:
        write_text(path, original)


def mutation_metadata(mutation: Mutation) -> dict:
    return {key: value for key, value in asdict(mutation).items() if key not in {"before", "after"}}
