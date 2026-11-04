"""Write query-id lists used by the evaluation scripts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=None, help="use snapshot query ids")
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    qids: list[str] = []
    if args.manifest:
        manifest = json.loads(args.manifest.read_text())
        for info in manifest.values():
            qids.extend(info["query_ids"])
    if args.qids:
        qids.extend(args.qids)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(sorted(set(qids)), indent=2))
    print(len(set(qids)), "queries ->", args.output)


if __name__ == "__main__":
    main()
