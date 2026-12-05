import json, pathlib, sys, time
root=pathlib.Path('/mnt/f/IR/IR')
sys.path.insert(0,str(root))
from scripts.s23.code_index import write_index
tasks=json.loads((root/'results/stage2_3/historical_index_tasks.json').read_text())
out_root=pathlib.Path('/home/three/ir-work/s23/indexes')
log=root/'results/stage2_3/historical_index_build.log'
for task in tasks:
 qid=task['qid']; src=pathlib.Path(task['source_tree']); out=out_root/qid
 if (out/'functions.jsonl').exists() and (out/'manifest.json').exists():
  print(json.dumps({'qid':qid,'status':'reused'}),flush=True)
  continue
 started=time.time(); manifest=write_index(src,out,repo=task['repo'],commit=task['base_commit'])
 row={'qid':qid,'status':'built','functions':manifest['functions'],'classes':manifest['classes'],'files':manifest['python_files'],'parse_failures':len(manifest['parse_failures']),'seconds':round(time.time()-started,3),'index_sha256':manifest['function_index_sha256']}
 print(json.dumps(row),flush=True)
 with log.open('a') as f: f.write(json.dumps(row)+'\n')
