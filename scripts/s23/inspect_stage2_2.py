import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def main():
    manifest = load("datasets/stage2_2/dataset_manifest.json")
    sample = load("results/s23/sample.json")
    gates = load("results/eval/stage2_2_merged_task_gates.json")

    print("MANIFEST", manifest["counts"], len(manifest["cases"]))
    print("SAMPLE LISTS", {k: len(v) for k, v in sample.items() if isinstance(v, list)})
    for key in ("development_candidates", "final_candidates", "reserve_candidates"):
        print(key)
        for row in sample.get(key, []):
            print(json.dumps(row, ensure_ascii=False, sort_keys=True))

    print("HISTORICAL GATE KEYS")
    for row in gates:
        print(row["qid"], sorted(row))
        print(json.dumps(row.get("index_result"), ensure_ascii=False, sort_keys=True))

    print("SAMPLE IDS")
    for key in ("development_candidates", "final_candidates", "reserve_candidates"):
        print(key, [row["case_id"] for row in sample.get(key, [])])


if __name__ == "__main__":
    main()
