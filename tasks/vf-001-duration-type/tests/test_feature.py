from datetime import timedelta

import click
from click.testing import CliRunner
from hypothesis import given, settings
from hypothesis import strategies as st
import pytest


@pytest.mark.requirement("R1", "R5")
@pytest.mark.parametrize(("value", "seconds"), [('2h30m', 9000), ('1d', 86400), ('1h61m59s', 7319), ('03s', 3), ('0s', 0), ('1h0m59s', 3659), ('7h61m59s', 28919), ('1h0m1s', 3601), ('1h61m1s', 7261), ('30s', 30), ('7h0m59s', 25259), ('7h0m1s', 25201), ('7h61m1s', 28861), ('5m', 300)])
def test_duration_conversion_and_cli(value, seconds):
    @click.command()
    @click.option("--span", type=click.Duration(), required=True)
    def command(span):
        assert isinstance(span, timedelta)
        click.echo(int(span.total_seconds()))

    result = CliRunner().invoke(command, ["--span", value])
    assert result.exit_code == 0, result.output
    assert result.output == f"{seconds}\n"


@pytest.mark.requirement("R1", "R3")
@given(days=st.integers(0, 12), hours=st.integers(0, 49),
       minutes=st.integers(0, 120), seconds=st.integers(0, 120), negative=st.booleans())
@settings(max_examples=35, derandomize=True, database=None)
def test_compound_duration_arithmetic(days, hours, minutes, seconds, negative):
    sign = "-" if negative else ""
    source = f"{sign}{days}d{hours}h{minutes}m{seconds}s"
    expected = (days * 86400 + hours * 3600 + minutes * 60 + seconds) * (-1 if negative else 1)
    assert click.Duration(allow_negative=True)(source) == timedelta(seconds=expected)


@pytest.mark.requirement("R2", "R3")
@pytest.mark.parametrize("source", [
    "", "-", "10", "1x", "1h2h", "5m1h", "2H", "2.5s", "+2s", "-0s",
    "-1d1m", "1h 2m", " 2s", "2s\n", "١s", "1000000000d", 60, b"1m",
])
def test_invalid_input(source):
    with pytest.raises(click.BadParameter):
        click.Duration()(source)


@pytest.mark.requirement("R3", "R5")
def test_programmatic_negative_and_none():
    negative = timedelta(microseconds=-1)
    with pytest.raises(click.BadParameter):
        click.Duration()(negative)
    assert click.Duration(allow_negative=True)(negative) == negative
    assert click.Duration()(None) is None
    assert click.Duration(allow_negative=True)("-999999999d") == timedelta.min


@pytest.mark.requirement("R4", "R5")
def test_inclusive_bounds_and_configuration():
    lower, upper = timedelta(seconds=30), timedelta(seconds=90)
    duration = click.Duration(minimum=lower, maximum=upper)
    assert duration("30s") == lower
    assert duration(upper) == upper
    with pytest.raises(click.BadParameter):
        duration("29s")
    with pytest.raises(click.BadParameter):
        duration(timedelta(seconds=91))
    with pytest.raises(TypeError):
        click.Duration(minimum=30)
    with pytest.raises(ValueError):
        click.Duration(minimum=upper, maximum=lower)


@pytest.mark.requirement("R5")
@pytest.mark.parametrize("default", ("5m", timedelta(seconds=300)))
def test_cli_default_and_metavar(default):
    @click.command()
    @click.option("--span", type=click.Duration(), default=default)
    def command(span):
        click.echo(span.total_seconds())

    runner = CliRunner()
    assert runner.invoke(command).output == "300.0\n"
    assert "--span DURATION" in runner.invoke(command, ["--help"]).output
