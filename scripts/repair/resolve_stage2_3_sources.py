"""Resolve all Stage 2.3 source trees and verify each one from Git HEAD."""

import json
import pathlib
import subprocess

root = pathlib.Path('/mnt/f/IR/IR')
path = root / 'scripts/repair/tasks_stage2_3.json'
rows = json.loads(path.read_text(encoding='utf-8'))
for row in rows:
    source = pathlib.Path(row['source_tree'])
    if row['group'] == 'development_history' and not source.is_dir():
        candidate = pathlib.Path('/home/three/ir-work/s23/src') / row['qid']
        if candidate.is_dir():
            source = candidate
    row['source_tree'] = str(source)
    if source.is_dir():
        head = subprocess.run(
            ['git', '-C', str(source), 'rev-parse', 'HEAD'],
            capture_output=True, text=True,
        )
        tree = subprocess.run(
            ['git', '-C', str(source), 'rev-parse', 'HEAD^{tree}'],
            capture_output=True, text=True,
        )
        row['source_head'] = head.stdout.strip() if head.returncode == 0 else ''
        row['source_tree_current'] = tree.stdout.strip() if tree.returncode == 0 else ''
    else:
        row['source_head'] = ''
        row['source_tree_current'] = ''
    row['source_verified'] = row['source_tree_current'] == row.get('base_tree')
path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
for row in rows:
    print(row['qid'], row.get('source_verified'), row.get('source_tree_current'), row.get('base_tree'))
