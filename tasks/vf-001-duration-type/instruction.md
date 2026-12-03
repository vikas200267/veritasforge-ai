# Bounded compound durations

Add a public click.Duration parameter type that converts compact time spans into datetime.timedelta values so applications can apply their own interval bounds.

The checkout is at pallets/click release 8.5.0 (8b19813f2bfca99f1018a587a8cf54fc959f2e5d). Work in /app.

## Requirements

- **R1** Export `click.Duration(*, allow_negative=False, minimum=None, maximum=None)`. Convert an ASCII, lowercase compound of unsigned integer `d`, `h`, `m`, and `s` tokens to `datetime.timedelta`. Accept zero and leading zeros. For example, `5m` is 300 seconds and `2h30m` is 9,000 seconds.
- **R2** Require each unit to occur at most once and to appear in descending order (`d`, `h`, `m`, `s`). Reject empty strings, unknown units, Unicode digits, uppercase units, bare numbers, decimals, embedded whitespace, a leading `+`, and values outside the `timedelta` range as `click.BadParameter`.
- **R3** Reject a leading `-` by default, including `-0s`. With `allow_negative=True`, apply the leading sign to the whole compound. A negative `timedelta` also requires `allow_negative=True`.
- **R4** Treat `minimum` and `maximum` as optional inclusive `timedelta` bounds. Report an out-of-bounds value as `click.BadParameter`. Reject a non-`timedelta` bound with `TypeError` and a minimum greater than the maximum with `ValueError`.
- **R5** Accept already converted `timedelta` values, applying the same sign and bounds checks. Preserve Click's normal handling of `None`. Use the type for command-line options and string or `timedelta` defaults, and expose `DURATION` as its default help metavar.

## Example

```python
@click.option("--timeout", type=click.Duration(minimum=timedelta(seconds=1)))
# --timeout 2h30m passes timedelta(seconds=9000) to the callback.
```

Put production changes in src/click. Keep the existing tests and pytest configuration intact. Use the standard library and Click's existing dependencies. Preserve behavior outside the specified feature.
