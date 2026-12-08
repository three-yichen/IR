# Stage 2.3 R2 Modern Standby Audit

## Source evidence

Windows System log events from `Microsoft-Windows-Kernel-Power` show that the
host entered S0 Modern Standby repeatedly. The experiment calls were matched by
their recorded start time and elapsed wall-clock time against the standby
intervals in `system_standby_intervals.json`.

The interval beginning at 2026-12-08 17:14:23 and ending at 18:38:58 is also
confirmed by a 3,265,589 ms system time jump. It affected two active calls,
which recorded 5,674.27 and 5,677.52 seconds although the configured hard limit
was 600 seconds.

## Marked calls

Eighteen calls across 17 Arms overlap a Modern Standby interval. Six calls are
`INVALID_TIMING`: their official repair result can be audited, but wall-clock
time, timeout behavior, or efficiency measurements are contaminated. Twelve
calls are `INVALID_OUTCOME_AND_TIMING`: they timed out, were hard terminated, or
lack a complete repair/evaluation record while standby was active.

The original Prompt, events, Patch, logs, official results, and run.json files
remain unchanged. The marking files are:

- `system_standby_intervals.json`: source standby intervals.
- `system_standby_affected_calls.json` and `.csv`: per-call audit.
- `invalid_arms.json` and `system_standby_affected_arms.csv`: Arms excluded from
  the formal analysis and requiring a controlled rerun.

## Use in analysis

The marked Arms are excluded from formal success-rate, strict-no-regression,
time, and token-cost comparisons. They are retained as diagnostic evidence.
Other completed Arms are unaffected unless their call interval overlaps one of
the recorded standby periods.
