# 第一阶段进度报告

更新时间：2026-11-17。本轮为“完善多策略代码检索系统”的第一次集中开发，范围为审计、版本感知检索、接口与界面整合、统一评测、测试与文档。不包含自动修复、失败反馈模块与 VS Code 插件。

## 1. 本轮完成

| 任务 | 状态 | 产物 |
|---|---|---|
| 审计 BM25 / SWERank / LocAgent / 自适应融合 | 完成 | reports/stage1_audit.md |
| 版本感知检索（base-commit 视图） | 完成 | app/versions.py、app/paths.py、scripts/build_doc_archive.py |
| 接口统一（scope 贯通 CLI / API / 前端 / 索引） | 完成 | app/index.py、app/cli.py、app/server.py、app/static/index.html |
| 统一评测（7 方法 × 2 作用域） | 完成 | scripts/eval/evaluate_app_methods.py、results/eval/*.jsonl / *.summary.json |
| 覆盖诊断 | 完成 | scripts/analysis/version_view_coverage.py、results/eval/version_view_coverage.json |
| 测试 | 完成 | tests/test_versions.py、tests/test_adaptive_search.py（46 项全部通过） |
| 文档 | 完成 | README、ADAPTIVE_RETRIEVAL.md、reports/*.md |

## 2. 关键结果

- 版本视图：79 个已索引快照，平均可见文件 203 → 918；路径级 Gold 覆盖率 77.3% → 100%（79/79）。
- 22 条探索集：BM25 R@10 0.651 → 0.697，dense 0.485 → 0.606，固定 RRF 0.731 → 0.776；protected 融合在本集合 R@10 0.901（属探索集，不是独立测试结论）。
- commit 作用域复现历史数字：BM25 0.227/0.606/0.652、dense 0.193/0.413/0.485、RRF 0.379/0.674/0.731、自适应 0.333/0.674/0.731，与 ADAPTIVE_RESULTS.md 第 2.1 节一致。
- 单查询中位耗时约 0.5 s（版本视图已物化、模型已加载）；首次查询含 BM25 建索引与模型加载。

## 3. 进行中

无。79 快照的两作用域评测已跑完并保存；未留下后台计算。

## 4. 未开始 / 下一轮优先

1. 函数级视图：把结构检索从文件级升级到符号级，验证跨文件假设。
2. 更大规模评测：当前 79 个快照覆盖 12 个仓库，需要把快照导出扩展到 41 条独立测试集以及更多 Query；导出脚本 scripts/locagent/export_snapshots.py 可复用，版本视图不依赖导出快照，但代码图仍按快照构建。
3. 融合策略的独立测试：protected 在探索集很高，需在冻结参数的独立测试集上复核。
4. /api/compare 的并发与缓存；前端批量评测视图。
5. 阶段二模块（自动修复、失败反馈、VS Code 插件）本轮明确不做。

## 5. 已知问题

- 提交序是 instance 创建时间代理，不是 git 拓扑序；跨分支案例（如 astropy-13453）解析可能偏差。
- 版本视图排除“只在 base 之后归档”的路径（astropy 约 93 条），属近似。
- 图覆盖随视图扩大而下降（astropy d16bfe05 92.4%），结构扩展在缺失路径上不触发。
- 路径级指标与早期 doc-id 指标不可直接比较，报告内已分列。
- 仓库内仍有 scripts/feedback/ 与 results/feedback/ 未跟踪文件（上一轮遗留），本轮未改动、未提交。

## 6. 下一轮恢复指引

环境：WSL Ubuntu，解释器 `/home/three/ir-work/venvs/swerank/bin/python`，工作目录 `/mnt/f/IR/IR`，数据根目录 `/home/three/ir-work`（可用 `IR_WORK` 覆盖）。

已有可复用缓存（不要重建）：

- `/home/three/ir-work/cache/doc_archive.sqlite`：语料文档归档，58,058 篇，构建 3.2 s。
- `/home/three/ir-work/views/<repo>/<commit>/`：79 个 base-commit 视图及 view.json。
- `/home/three/ir-work/cache/swerank/`：dense 向量；`/home/three/ir-work/graphs/`：代码图。

常用命令：

```bash
# 单元测试
/home/three/ir-work/venvs/swerank/bin/python -m unittest discover -s tests -v

# 覆盖诊断（读缓存，约 1 s）
/home/three/ir-work/venvs/swerank/bin/python scripts/analysis/version_view_coverage.py \
  --output results/eval/version_view_coverage.json

# 统一评测：22 条探索集，两作用域，7 方法
/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py \
  --qids results/adaptive/qids_version_22.json \
  --output results/eval/app_methods_22.jsonl \
  --summary results/eval/app_methods_22.summary.json

# 统一评测：全部 79 个已索引快照
/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py \
  --all-snapshots \
  --output results/eval/app_methods_79.jsonl \
  --summary results/eval/app_methods_79.summary.json

# 中断后可从已有 jsonl 重新汇总
/home/three/ir-work/venvs/swerank/bin/python scripts/analysis/summarize_app_methods.py \
  results/eval/app_methods_79.jsonl

# 启动应用
/home/three/ir-work/venvs/swerank/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8010
```

验收口径：单元测试全绿；`/api/search` 返回 scope、ranked、expanded、coverage、strategy、timing；前端可切换 Version scope；version 作用域的 Gold 覆盖率为 1.0。

## 7. 本轮运行记录

| 项目 | 记录 |
|---|---|
| 实际耗时 | 约 38 分钟（19:18–19:56，Asia/Shanghai） |
| 测试 | `python -m unittest discover -s tests`：46 项全部通过 |
| 接口冒烟 | 本机 uvicorn 8099：GET /、/api/params、/api/repos、/api/sample，POST /api/search（version 与 commit）、POST /api/compare 全部 200；未知快照返回 404 |
| CLI 冒烟 | --method bm25 + --scope version（967 文件）与 --scope commit（226 文件）均正常 |
| 评测 | 22 条探索集（308 次检索）与 79 个快照（1,106 次检索）全部完成并落盘 |
| 子进程 | uvicorn 已关闭；评测与归档构建均正常退出；无遗留后台任务 |
