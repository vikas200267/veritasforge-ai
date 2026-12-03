# Ordered CliRunner output events

Add opt-in write-level events to CliRunner so tests can assert the stream, order and raw bytes of interleaved Python output.

The checkout is at pallets/click release 8.5.0 (8b19813f2bfca99f1018a587a8cf54fc959f2e5d). Work in /app.

## Requirements

- **R1** Accept `capture_events=False` on `click.testing.CliRunner`. Every `Result` exposes `output_events` as a tuple of `(stream, bytes)` tuples. It is empty when the option is disabled or nothing was written.
- **R2** During opted-in sys capture, emit one event per nonempty Python stdout/stderr text or buffer write, labeled `stdout` or `stderr`, in chronological order without merging adjacent writes. Encode text by using the configured runner charset and retain raw binary bytes. Empty writes and flushes do not create events.
- **R3** Preserve output through `stdout_bytes`, `stderr_bytes` and `output_bytes`. For opted-in sys capture, joining the events in order yields `output_bytes`, and filtering by stream yields the corresponding per-stream bytes.
- **R4** Keep captured events when a command fails and `CliRunner` returns a result. Events do not leak across sequential or nested invocations, and earlier results remain unchanged.
- **R5** Raise `ValueError` when `capture_events=True` is combined with `capture='fd'`. Keep sys capture, echoing of stdin when requested, and the shape of the public `isolation` context-manager result compatible.

## Example

```python
result = CliRunner(capture_events=True).invoke(tool)
assert result.output_events == (("stdout", b"start\n"), ("stderr", b"warn\n"))
```

Put production changes in src/click. Keep the existing tests and pytest configuration intact. Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.
