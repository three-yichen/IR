# Stage 2.3 R2 Launch Report

- Batch ID: `s23-r2-20261207-222944`
- Git commit: `b8e89f550614118f205327d265d104b8a3fd3632`
- Remote: `origin` is configured. Local commits `d6ff78b`, `fe9e763`, and
  `b8e89f5` are
  pending because the GitHub push connection did not respond.
- Queue: 110 Arms in total.
- Arm counts: S23-A 22, S23-B 22, S23-C 22, S23-D 22, S23-E 22.
- Observed state after the final recovery check: 4 COMPLETED, 3 RUNNING, 103 PENDING.
- Supervisor PID: 791.
- Scheduler/Worker PID: 900.
- Supervisor log: `logs/stage2_3/r2/s23-r2-20261207-222944.supervisor.log`
- Results: `results/repair/final_s23_r2/s23-r2-20261207-222944/`
- Per-invocation events: `runs/<case>/<arm>/attempts/attempt-*/invocation_events.jsonl`
- Per-invocation Token records: `runs/<case>/<arm>/attempts/attempt-*/usage_events.jsonl`
- Raw Codex events: `runs/<case>/<arm>/attempts/attempt-*/codex_events.jsonl`
- Persistent queue: `results/repair/final_s23_r2/s23-r2-20261207-222944/batch_queue.json`
- Supervisor state: `results/repair/final_s23_r2/s23-r2-20261207-222944/supervisor.json`
- Resources observed: 15 GiB RAM, about 14 GiB available; `F:` 150 GiB free; 22 CPUs.
- The queue and per-Arm `run.json` checkpoints support `--resume`.
- The supervisor restarts the scheduler with `--resume` after a nonzero exit, up to 20 times.

## Time limits and Token capture

Each invocation receives an initial prompt stating the 480-second preferred phase and 600-second hard limit. The runner records `SOFT_TIMEOUT` at 480 seconds and `STOP_REQUESTED` at 540 seconds. This Codex execution channel has no supported live stdin reminder or safe interrupt after the initial prompt, so the initial prompt is the actual reminder mechanism and the final process tree is terminated at the 600-second hard deadline. Usage is written to `usage_events.jsonl` and `live_usage.json` as soon as a `turn.completed` event arrives; missing usage remains missing and is never replaced by zero.

## Resume command

```bash
cd /mnt/f/IR/IR
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_stage2_3_experiment \
  --tasks scripts/repair/tasks_stage2_3.json \
  --groups development development_history \
  --arms S23-A S23-B S23-C S23-D S23-E \
  --run-root results/repair/final_s23_r2/s23-r2-20261207-222944 \
  --codex-timeout 600 --soft-timeout 480 --test-timeout 1200 \
  --context-budget 5000 --seed 20261207 --jobs 3 --resume \
  --batch-id s23-r2-20261207-222944
```

## Progress commands

```bash
ps -p 791,900 -o pid,ppid,sid,stat,etime,cmd
tail -f logs/stage2_3/r2/s23-r2-20261207-222944.supervisor.log
cat results/repair/final_s23_r2/s23-r2-20261207-222944/supervisor.json
cat results/repair/final_s23_r2/s23-r2-20261207-222944/batch_queue.json
```

## Earlier launch

`s23-r2-20261207-220903` was stopped during launch validation because it shortened the hard deadline to 540 seconds. Its directory is retained as an invalid preliminary run and is not part of the formal batch.

## Recovery audit

The first formal supervisor was PID 2347 and its scheduler was PID 2349. Two
early arms failed because concurrent writers used the same temporary queue
file. The queue now uses unique temporary names and every publication is
serialized. Those two arms were returned to the durable queue rather than
counted as repair failures.

`sphinx-doc__sphinx-9128/S23-A` was interrupted by the outer `subprocess.run`
timeout while copying its source tree. Its `run.json` is retained but marked
invalid for outcome analysis. The same case and arm will run again with a new
invocation ID; the interrupted row is not an algorithm failure.

The final supervisor was started with `setsid`, ignores SIGHUP, writes to the
supervisor log, and launches the scheduler with `--resume`. The complete 110
Arm queue remains durable in `batch_queue.json`.
