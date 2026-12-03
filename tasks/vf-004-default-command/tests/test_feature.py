import click
from click.testing import CliRunner
import pytest


def make_group(**settings):
    calls = []

    @click.group(default_command="status", **settings)
    @click.option("--verbose", is_flag=True)
    @click.pass_context
    def tool(ctx, verbose):
        calls.append(("group", ctx.invoked_subcommand, verbose))
        ctx.obj = {"v": verbose}

    @tool.command()
    @click.option("--format", default="text")
    @click.pass_obj
    def status(obj, format):
        calls.append(("status", obj, format))

    @tool.command()
    def sync():
        calls.append(("sync",))

    return tool, calls


@pytest.mark.requirement("R1", "R2", "R4")
@pytest.mark.parametrize(("args", "command", "verbose"), [(['--verbose'], 'status', True), (['sync'], 'sync', False), (['--verbose', 'sync'], 'sync', True), (['status'], 'status', False), ([], 'status', False), (['--verbose', 'status'], 'status', True)])
def test_routes_with_and_without_an_explicit_command(args, command, verbose):
    tool, calls = make_group()
    result = CliRunner().invoke(tool, args, default_map={"status": {"format": "wide"}})
    assert result.exit_code == 0, result.output
    assert calls == [
        ("group", command, verbose),
        ("status", {"v": verbose}, "wide") if command == "status" else ("sync",),
    ]


@pytest.mark.requirement("R2")
def test_unknown_tokens_and_missing_default():
    tool, calls = make_group()
    result = CliRunner().invoke(tool, ["mystery"])
    assert result.exit_code == 2 and "mystery" in result.output
    assert calls == []
    tool.commands.pop("status")
    result = CliRunner().invoke(tool)
    assert result.exit_code == 2 and "status" in result.output
    assert calls == []


@pytest.mark.requirement("R3", "R4")
def test_text_help_and_explicit_no_args_are_preserved():
    tool, calls = make_group(no_args_is_help=True)
    runner = CliRunner()
    for args, status in ((["--help"], 0), ([], 2)):
        result = runner.invoke(tool, args)
        assert result.exit_code == status, result.output
        assert "[COMMAND] [ARGS]..." in result.output
        assert not calls
    assert runner.invoke(tool, ["--verbose"]).exit_code == 0
    assert calls[0] == ("group", "status", True)


@pytest.mark.requirement("R3", "R4")
def test_nested_defaults_with_invoke_without_command():
    calls = []

    @click.group(default_command="nested", invoke_without_command=True)
    @click.pass_context
    def parent(ctx):
        calls.append(ctx.invoked_subcommand)

    @parent.group(default_command="leaf", subcommand_metavar="ACTION")
    @click.pass_context
    def nested(ctx):
        calls.append(ctx.invoked_subcommand)

    @nested.command()
    def leaf():
        calls.append("ran-leaf")

    runner = CliRunner()
    assert runner.invoke(parent).exit_code == 0
    assert calls == ["nested", "leaf", "ran-leaf"]
    assert "ACTION" in runner.invoke(parent, ["nested", "--help"]).output


@pytest.mark.requirement("R5")
def test_resilient_parsing_and_invalid_configurations():
    with pytest.raises(ValueError):
        click.Group(default_command="status", chain=True)
    with pytest.raises(ValueError):
        click.Group(default_command="")
    tool, calls = make_group()
    context = tool.make_context("tool", [], resilient_parsing=True)
    with pytest.raises(click.UsageError):
        tool.invoke(context)
    assert not calls

    @click.group(invoke_without_command=True)
    def no_default():
        click.echo("no default")

    assert CliRunner().invoke(no_default).output == "no default\n"
