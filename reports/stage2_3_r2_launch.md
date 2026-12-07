# Stage 2.3 R2 Launch Report

- Batch ID: `s23-r2-20261207-222944`
- Git commit: `6d55f4a9b833835c63482e4773b34d6e6987496d`
- Remote: `origin` is configured; this commit was not pushed.
- Queue: 110 Arms in total.
- Arm counts: S23-A 22, S23-B 22, S23-C 22, S23-D 22, S23-E 22.
- Observed state at 2026-12-07T22:37:33+08:00: RUNNING 2, PENDING 108, COMPLETED 0.
- Supervisor PID: 2347.
- Scheduler/Worker PID: 2349.
- Active Codex child PIDs observed: 2577 and 2578.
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
ps -p 2347,2349 -o pid,ppid,sid,stat,etime,cmd
tail -f logs/stage2_3/r2/s23-r2-20261207-222944.supervisor.log
cat results/repair/final_s23_r2/s23-r2-20261207-222944/supervisor.json
cat results/repair/final_s23_r2/s23-r2-20261207-222944/batch_queue.json
```

## Earlier launch

`s23-r2-20261207-220903` was stopped during launch validation because it shortened the hard deadline to 540 seconds. Its directory is retained as an invalid preliminary run and is not part of the formal batch.
