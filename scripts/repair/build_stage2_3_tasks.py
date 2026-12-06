import json, pathlib
root=pathlib.Path('/mnt/f/IR/IR')
dev=json.loads((root/'datasets/stage2_2/development/manifest.json').read_text(encoding='utf-8'))
final=json.loads((root/'datasets/stage2_2/final_test/manifest.json').read_text(encoding='utf-8'))
rows=[]
for c in [*dev['cases'],*final['cases']]:
 rows.append({
  'qid':c['case_id'],'group':c['group'],'repo':c['repo'],
  'base_commit':c['base_commit'],'base_tree':c.get('expected_tree'),
  'source_tree':c['source_tree'],'issue':str(pathlib.Path(c['issue_path']).name),
  'issue_path':c['issue_path'],'gold_path':c['gold_path'],
  'test_spec_path':c.get('test_spec_path'),'index_path':c['index_path'],
  'dense_path':c['dense_path'],'official_base_gate':c.get('official_base_gate'),
  'official_gold_gate':c.get('official_gold_gate'),
  'historical_base_gate':c.get('historical_base_gate'),
  'historical_gold_gate':c.get('historical_gold_gate'),
  'docker_image':c.get('docker_image'),
 })
path=root/'scripts/repair/tasks_stage2_3.json'
path.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print(len(rows),path)
