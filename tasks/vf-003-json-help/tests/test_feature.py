import json

import click
from click.testing import CliRunner
import pytest


@pytest.mark.requirement("R1", "R2", "R3", "R5")
def test_eager_schema_without_runtime_values():
    calls = []

    class AnonymousType(click.ParamType):
        def convert(self, value, param, ctx):
            return value

    def lazy_default():
        calls.append("default")
        return object()

    @click.command(add_help_json=True, help="Édition du catalogue")
    @click.argument("resource", type=AnonymousType())
    @click.option("-L", "--limit", type=int, help="Maximum rows", required=True)
    @click.option("--live/--offline", default=True)
    @click.option("--opaque", type=click.UNPROCESSED, default=lazy_default, envvar="VF_JSON_VALUE")
    @click.option("--internal", hidden=True)
    def command(**params):
        calls.append(params)

    result = CliRunner().invoke(command, ["--help-json"], env={"VF_JSON_VALUE": "private"})
    assert result.exit_code == 0, result.output
    assert calls == []
    data = json.loads(result.output)
    assert data == {
        "schema_version": 1,
        "name": "command",
        "help": "Édition du catalogue",
        "parameters": [
            {"kind": "argument", "name": "resource", "type": "AnonymousType",
             "required": True, "help": None, "flags": []},
            {"kind": "option", "name": "limit", "type": "integer",
             "required": True, "help": "Maximum rows", "flags": ["-L", "--limit"]},
            {"kind": "option", "name": "live", "type": "boolean",
             "required": False, "help": None, "flags": ["--live", "--offline"]},
            {"kind": "option", "name": "opaque", "type": "text",
             "required": False, "help": None, "flags": ["--opaque"]},
        ],
        "commands": [],
    }
    invalid_value = CliRunner().invoke(command, ["--limit", "bad-int", "--help-json"])
    assert invalid_value.exit_code == 0, invalid_value.output
    assert json.loads(invalid_value.output)["schema_version"] == 1
    assert calls == []


@pytest.mark.requirement("R2", "R3")
@pytest.mark.parametrize("nested_name", ['beta-0', 'beta-1', 'beta-2'])
def test_group_lists_visible_children_and_nested_invocation_name(nested_name):
    @click.group(add_help_json=True)
    def root():
        pass

    @root.command("zulu", help="Last action")
    def last():
        pass

    @root.command("secret", hidden=True)
    def secret():
        pass

    @click.command("internal-name", add_help_json=True, help="First action")
    def child():
        pass

    root.add_command(child, name=nested_name)
    runner = CliRunner()
    root_json = json.loads(runner.invoke(root, ["--help-json"]).output)
    assert root_json["commands"] == [
        {"name": nested_name, "help": "First action"},
        {"name": "zulu", "help": "Last action"},
    ]
    result = runner.invoke(root, [nested_name, "--help-json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["name"] == nested_name


@pytest.mark.requirement("R4")
def test_text_help_primary_collision_and_help_alias():
    @click.command(add_help_json=True)
    def configured():
        pass

    @click.command(add_help_json=True)
    @click.option("--help-json", is_flag=True)
    def claimed(help_json):
        click.echo(f"claimed:{help_json}")

    @click.command(add_help_json=True, context_settings={"help_option_names": ["--help-json"]})
    def alias():
        pass

    runner = CliRunner()
    normally = runner.invoke(configured, ["--help"])
    assert normally.exit_code == 0
    assert "Usage:" in normally.output and "--help-json" in normally.output
    assert runner.invoke(claimed, ["--help-json"]).output == "claimed:True\n"
    assert "Usage:" in runner.invoke(alias, ["--help-json"]).output


@pytest.mark.requirement("R4")
def test_secondary_option_spelling_owns_the_flag():
    @click.command(add_help_json=True)
    @click.option("--use-json/--help-json", default=True)
    def claimed(use_json):
        click.echo(use_json)

    result = CliRunner().invoke(claimed, ["--help-json"])
    assert result.exit_code == 0, result.output
    assert result.output == "False\n"


@pytest.mark.requirement("R5")
def test_disabled_and_resilient():
    @click.command(add_help_json=False)
    def disabled():
        pass

    @click.command(add_help_json=True)
    def enabled():
        pass

    assert CliRunner().invoke(disabled, ["--help-json"]).exit_code == 2
    assert enabled.make_context("enabled", ["--help-json"], resilient_parsing=True)
