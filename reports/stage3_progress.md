# Stage 3 Progress

Updated: 2026-12-05

## Current status

- Git branch: `stage2.3`
- Last committed checkpoint: `a20df84`
- Frozen sampling: unchanged (`results/s23/sample.json`)
- Official gate passes: 5 cases (all in the final-test candidate list)
- Development-set full passes: 0 / 15
- The final-test set is not being treated as complete while development preparation is unfinished.

## Resource audit and cleanup

- Completed the Docker image, container, volume, build-cache, Git-mirror and cache inventory.
- Removed two unused hello-world containers, their sole image, Docker build cache and two
  zero-byte failed-download files. The measured release was 666,230,784 bytes.
- Preserved all SWE-bench case images, Git mirrors, datasets, models, indexes, Dense vectors,
  historical results and formal logs.
- The `lucene-lab` container was intentionally retained because its purpose is not yet established.

## Candidate and image status

- Authoritative metadata rows: 2,294.
- Complete repair candidates: 489.
- Eligible after excluding four historical overlaps: 485.
- Frozen final candidates: 30; ordered reserves: 30; development candidates: 15.
- Local source and metadata are available; no dataset download is required.
- The previous image pull reached development candidate 10 before WSL stopped.
- Completed images must be inventoried after WSL recovery; existing tags are not pulled again.

## Official gate status

The following five final candidates have Base/PASS and Gold/PASS evidence:

- `astropy__astropy-14369`
- `django__django-16938`
- `mwaskom__seaborn-3069`
- `pallets__flask-5014`
- `mwaskom__seaborn-3187`

`psf__requests-1724` remains unresolved and is classified as an execution/infrastructure
issue pending a correct official-Harness rerun. It is not counted as a case-quality failure.

## Infrastructure blocker

- WSL stopped overnight and now fails to create the Ubuntu instance with
  `Wsl/Service/CreateInstance/E_FAIL`.
- Windows reports the F: volume has only about 14 MB free while it contains the
  127,232,114,688-byte Ubuntu virtual disk.
- Residual WSL/VM processes are owned by system services and cannot be stopped from the
  current session. A Windows restart is required to release the virtual-disk handles.
- This is an infrastructure failure, not a case gate result.

## Recovery after Windows restart

1. Start Ubuntu and verify Docker and the F: volume.
2. Resume the image pull only for tags absent from `docker image inspect`; never pull a local tag again.
3. Review the image-pull status and rerun only unfinished cases.
4. Execute the official Harness Base/Gold gates in development-candidate order.
5. Build or reuse exact source trees, function indexes, graphs and retrieval smoke evidence.
6. Complete all 15 development cases before proceeding to the final-test candidates.

No formal A/B/C/D/E repair experiment has been started in this round.
