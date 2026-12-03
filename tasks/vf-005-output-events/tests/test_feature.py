import sys

import click
from click.testing import CliRunner
import pytest


@pytest.mark.requirement("R1", "R2", "R3")
@pytest.mark.parametrize("writes", [[('stdout', 'a'), ('stderr', 'é'), ('stdout', b'\xff'), ('stderr', ''), ('stdout', 'b')], [('stderr', b'\xff'), ('stderr', 'one'), ('stderr', 'two'), ('stdout', b'\x00')], [('stdout', 'ok\n'), ('stderr', b'\x00'), ('stderr', 'ok\n'), ('stderr', b'\x98'), ('stderr', 'ok\n')], [('stderr', 'ok\n'), ('stdout', b'\x98'), ('stderr', b'\x98'), ('stderr', b'\x98'), ('stdout', b'\x98')], [('stderr', 'é'), ('stderr', 'ok\n'), ('stderr', 'ok\n'), ('stderr', b'\x00'), ('stdout', 'ok\n')]])
def test_chronological_text_and_raw_writes(writes):
    @click.command()
    def command():
        for name, value in writes:
            stream = getattr(sys, name)
            if isinstance(value, str):
                stream.write(value)
            else:
                stream.buffer.write(value)
            if not value:
                stream.flush()

    result = CliRunner(charset="latin-1", capture_events=True).invoke(command)
    assert result.exit_code == 0, result.exception
    expected = tuple(
        (name, value.encode("latin-1") if isinstance(value, str) else value)
        for name, value in writes if value
    )
    assert result.output_events == expected
    assert result.output_bytes == b"".join(value for _, value in expected)
    assert result.stdout_bytes == b"".join(value for name, value in expected if name == "stdout")
    assert result.stderr_bytes == b"".join(value for name, value in expected if name == "stderr")


@pytest.mark.requirement("R1", "R2")
def test_disabled_empty_and_echo_behavior():
    @click.command()
    def noisy():
        click.echo("ok")

    @click.command()
    def empty():
        sys.stdout.write("")
        sys.stderr.buffer.write(b"")
        sys.stderr.flush()

    runner = CliRunner(capture_events=True)
    assert runner.invoke(noisy).output_events == (("stdout", b"ok\n"),)
    disabled = CliRunner().invoke(noisy)
    assert disabled.output_events == () and disabled.stdout == "ok\n"
    assert runner.invoke(empty).output_events == ()


@pytest.mark.requirement("R4")
def test_reused_runner_keeps_independent_results_and_failure_output():
    runner = CliRunner(capture_events=True)

    @click.command()
    def inner():
        sys.stderr.write("inner")

    @click.command()
    def outer():
        sys.stdout.write("first")
        assert runner.invoke(inner).output_events == (("stderr", b"inner"),)
        sys.stderr.write("second")
        raise RuntimeError("stop")

    before = runner.invoke(outer)
    after = runner.invoke(inner)
    assert isinstance(before.exception, RuntimeError)
    assert before.output_events == (("stdout", b"first"), ("stderr", b"second"))
    assert after.output_events == (("stderr", b"inner"),)


@pytest.mark.requirement("R5")
def test_fd_is_incompatible_and_isolation_contract_is_unchanged():
    with pytest.raises(ValueError):
        CliRunner(capture="fd", capture_events=True)
    with CliRunner(capture_events=True).isolation() as streams:
        sys.stdout.write("x")
        assert len(streams) == 3
        assert streams[0].getvalue() == b"x"


@pytest.mark.requirement("R5")
def test_echo_stdin_is_recorded_as_stdout():
    @click.command()
    def command():
        sys.stdin.read(1)
        sys.stderr.write("done")

    result = CliRunner(echo_stdin=True, capture_events=True).invoke(command, input="x")
    assert result.exit_code == 0
    assert result.output_events == (("stdout", b"x"), ("stderr", b"done"))
