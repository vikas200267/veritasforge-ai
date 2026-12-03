import click
from click.testing import CliRunner
import pytest


def make_deploy():
    calls = []

    @click.command(option_rules=[
        click.OptionRule.exclusive("local", "remote"),
        click.OptionRule.requires("remote", "region"),
        click.OptionRule.at_least_one("local", "remote"),
    ])
    @click.option("--local/--no-local", default=True, envvar="VF_LOCAL_TEST")
    @click.option("--remote/--no-remote", envvar="VF_REMOTE_TEST")
    @click.option("--region", default="fallback", envvar="VF_REGION_TEST")
    def deploy(local, remote, region):
        calls.append((local, remote, region))

    return deploy, calls


@pytest.mark.requirement("R1", "R2", "R3", "R5")
@pytest.mark.parametrize(("args", "code", "names", "omit"), [(['--no-remote'], 2, ('remote', 'region'), ()), (['--local', '--region', 'asia'], 0, (), ()), (['--no-remote', '--region', 'north'], 0, (), ()), (['--region', 'asia'], 2, ('remote', 'local'), ()), (['--local'], 0, (), ()), (['--local', '--remote', '--region', 'asia'], 2, ('local', 'remote'), ('region',)), (['--remote', '--region', 'asia'], 0, (), ()), ([], 2, ('remote', 'local'), ()), (['--local', '--remote'], 2, ('local', 'remote'), ('region',)), (['--remote'], 2, ('remote', 'region'), ('local',))])
def test_option_rules_order_and_callback(args, code, names, omit):
    deploy, calls = make_deploy()
    result = CliRunner().invoke(deploy, args)
    assert result.exit_code == code, result.output
    assert bool(calls) == (code == 0)
    for name in names:
        assert name in result.output
    for name in omit:
        assert name not in result.output


@pytest.mark.requirement("R3")
def test_environment_counts_and_default_map_does_not():
    deploy, calls = make_deploy()
    runner = CliRunner()
    result = runner.invoke(deploy, env={"VF_REMOTE_TEST": "true", "VF_REGION_TEST": "east"})
    assert result.exit_code == 0, result.output
    assert calls == [(True, True, "east")]
    result = runner.invoke(deploy, env={"VF_REMOTE_TEST": "true"}, default_map={"region": "west"})
    assert result.exit_code == 2
    assert "remote" in result.output and "region" in result.output
    assert len(calls) == 1
    result = runner.invoke(deploy, ["--local"], env={"VF_REMOTE_TEST": "true"})
    assert result.exit_code == 2
    assert "local" in result.output and "remote" in result.output


@pytest.mark.requirement("R3", "R5")
def test_prompt_is_an_active_source():
    @click.command(option_rules=[click.OptionRule.requires("remote", "region")])
    @click.option("--remote", is_flag=True)
    @click.option("--region", prompt=True)
    def command(remote, region):
        click.echo(region)

    result = CliRunner().invoke(command, ["--remote"], input="north\n")
    assert result.exit_code == 0, result.output
    assert result.output.endswith("north\n")


@pytest.mark.requirement("R4")
@pytest.mark.parametrize("name", ["missing", "item", "internal"])
def test_unknown_argument_and_internal_names(name):
    @click.command(option_rules=[click.OptionRule.at_least_one(name)])
    @click.argument("item", required=False)
    @click.option("--internal", is_flag=True, expose_value=False)
    def command(item):
        pytest.fail("the command ran with an invalid option rule")

    result = CliRunner().invoke(command)
    assert isinstance(result.exception, ValueError)
    assert name in str(result.exception)


@pytest.mark.requirement("R4")
def test_invalid_members():
    for members in ((), ("remote", "remote"), ("",), (None,)):
        with pytest.raises(ValueError):
            click.OptionRule.exclusive(*members)


@pytest.mark.requirement("R5")
def test_eager_help_resilient_parsing_and_group_rules():
    deploy, calls = make_deploy()
    help_result = CliRunner().invoke(deploy, ["--help"])
    assert help_result.exit_code == 0
    assert not calls
    ctx = deploy.make_context("deploy", [], resilient_parsing=True)
    assert ctx.params["region"] == "fallback"

    @click.group(option_rules=[click.OptionRule.at_least_one("local")])
    @click.option("--local", is_flag=True)
    def group(local):
        calls.append("group")

    @group.command()
    def child():
        calls.append("child")

    assert CliRunner().invoke(group, ["child"]).exit_code == 2
    assert not calls
    assert CliRunner().invoke(group, ["--local", "child"]).exit_code == 0
    assert calls == ["group", "child"]

    @click.command()
    def unrestricted():
        return 4

    assert CliRunner().invoke(unrestricted, standalone_mode=False).return_value == 4
