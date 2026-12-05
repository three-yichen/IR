# Stage 2.2 Cleanup

## Result

Cleanup was executed with an explicit manifest. WSL available space increased from 836,031,549,440 bytes to 885,111,947,264 bytes, releasing 49,080,397,824 bytes (45.71 GiB). Docker storage decreased from 125.7 GB to 79.24 GB, and image labels decreased from 62 to 36.

The cleanup removed 28 source snapshots, 27 file-index directories, 14 case Dense directories, 12 image-Git directories, 26 rejected-candidate image labels, one exited inspection container, and four aborted/corrupt Git download files. These assets belonged to candidates outside the frozen 27. The manifest records one row per exact case-directory path, image label, container and download residue.

The exact byte size of each of the 81 deleted case directories was not captured before deletion, so those cells remain blank and are marked `not_captured_before_deletion`; they are not reported as zero. The measured aggregate explicit-file deletion was 3,662,273,147 bytes. Docker layer sizes are not attributed to individual labels. The authoritative total storage effect is the before/after filesystem and Docker measurements below.

## Preserved assets

All 27 frozen-case sources, Gold patches, TestSpecs, valid indexes and graphs remain. `mwaskom__seaborn-3069` has no case-specific Dense directory; this is explicitly recorded as a retrieval-stage asset gap and does not change its official Base/Gold admission. All nine historical development cases retain their separate A-E results. The authoritative Git mirrors, shared 58,058-document Dense cache, embedding model, SWE-bench metadata, historical logs and prompts were preserved. `lucene-lab` remains because its purpose is not established.

## Evidence

- `results/repair/stage2_2_cleanup_manifest.csv`
- `results/eval/stage2_2_storage_before_after.json`
- `results/eval/stage2_2_storage_inventory.csv`
- `reports/stage2_2_storage_audit.md`
