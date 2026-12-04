# Stage 3 Storage Audit

- Work root: `/home/three/ir-work`
- Filesystem resources measured: **4,787,879,096 bytes** (4.46 GiB).
- Inventory rows: **22**; machine-readable inventory: `results/eval/stage3_storage_inventory.csv`.
- Docker Volumes: none.
- Protected resources: authoritative datasets, models, Git mirrors, Stage 2.3 sources, Gold/TestSpec, indexes, Dense vectors, logs and formal results.

## Docker usage before cleanup

```text
TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE
Images          28        2         47.25GB   -3.369e+07B (0%)
Containers      3         0         773.2MB   773.2MB (100%)
Local Volumes   0         0         0B        0B
Build Cache     37        0         1.321GB   319.6MB
```

## Cleanup candidates

The two `hello-world` containers and image are test residue. Docker build cache is regenerable. A zero-byte Matplotlib test archive and its error log are failed-download residue. The `lucene-lab` container has an unclear purpose and remains untouched.
