import json
from pathlib import Path
from codeir.indexing import IndexManager
from codeir.projects import ProjectRegistry
from codeir.search import search,evidence_pack
root=Path("/mnt/f/IR/IR")
projects=ProjectRegistry(root/".scratch/codeir-final-repro/projects")
record=projects.register(str(root/"test_cases/codeir_orderflow_demo/repository"))
idx=IndexManager(projects=projects,data_dir=Path("/home/three/.codeir/indexes"))
rev=idx.registry.repository(record["project_id"]).resolve("HEAD",include_worktree_fingerprint=False)
iid=idx.index_id(record["project_id"],rev)
loaded=idx.load(record["project_id"],iid)
print("INDEX",iid,len(loaded.files),len(loaded.functions))
issue=json.loads((Path("/home/three/.codeir/jobs/d76d061531bb402fbca2f16c574b849e/task.json")).read_text(encoding="utf-8"))["request"]["issue"]
res=search(loaded,issue,method="D+",top_k=10)
pack=evidence_pack(res,token_budget=5000)
print(json.dumps({"scope":res["scope"],"routing":res["routing"],"timing":res["timing"],"files":res["files"],"functions":res["functions"],"metadata":res["function_metadata"],"pack":pack},ensure_ascii=False,indent=2))
