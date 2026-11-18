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

## 8. 2026-11-18 更新：Git 版本一致性验证与修复

本轮只做一件事：确认 version 视图是否等于真实 base commit，并修复。详细报告见 reports/stage1_version_integrity.md，逐快照结果见 results/eval/version_integrity.csv。

| 项目 | 结果 |
|---|---|
| 验证的 Commit | 79 / 79（11 个仓库），全部从 GitHub 按 SHA 浅拉取到本地 bare 部分克隆 |
| 逐文件比对 | 67,385 个文件，内容一致 67,385，不一致 0，缺失 0，额外 0 |
| 旧实现错误量 | 9.48% 路径不在目标 Commit；8.07% 文件内容错误；1,735 个应索引文件缺失 |
| Gold 路径覆盖率 | 仍为 1.000（91/91）；覆盖率不再等同于“内容正确”，两个指标分开报告 |
| 测试 | 53 项全部通过（新增 7 项 Git 版本测试：真实内容、同路径不同版本、跨分支、删除/重命名、缺归档、未知 Commit、七策略共用视图） |
| 检索影响（22 条） | R@10 基本持平（dense 0.606→0.621、selective 0.686→0.731，其余不变）；融合类 MRR 下降约 1.7pp |

代码变更：

- app/gitobjects.py（新增）、app/versions.py（Git tree 优先、blob 哈希匹配、来源标注、SCHEMA 2）、app/index.py（无向量文件处理与覆盖告警）、app/server.py 与前端（显示视图来源与验证状态）。
- scripts/gitify_mirrors.py、scripts/verify_version_views.py、scripts/analysis/legacy_view_audit.py。
- tests/test_git_versions.py。

可复用缓存：

- /home/three/ir-work/gitmirror/*.git：11 个 bare 部分克隆，含 79 个 base commit 的 tree，可离线使用。
- /home/three/ir-work/views/：全部重建为 Git 校验视图，view.json 含 source=git、verified=true、内容匹配与缺失计数。

未完成 / 下一轮：

1. 语料中其余 repo+commit 快照（约 400 个）未取树验证；如需，扩展 scripts/gitify_mirrors.py 的输入即可。
2. 79 快照的新视图评测已完成：R@10 为 BM25 0.612、dense 0.603、RRF 0.779、adaptive 0.748、protected 0.814、confidence 0.779、selective 0.754（旧视图同口径 0.606/0.587/0.754/0.748/0.814/0.754/0.729），Gold 覆盖率仍为 1.000。
3. Protected 融合的独立测试可以在已验证视图上开始；建议先固定 splits/test_queries.json，再补跑 45 条测试集快照。
4. 浅克隆不支持祖先关系查询；若后续需要 merge-base 级别判断，需改为完整克隆或 depth 更大的拉取。

恢复命令：

    /home/three/ir-work/venvs/swerank/bin/python -m unittest discover -s tests -v
    /home/three/ir-work/venvs/swerank/bin/python scripts/verify_version_views.py --rebuild --output results/eval/version_integrity.csv --summary results/eval/version_integrity.summary.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py --all-snapshots --scopes version --output results/eval/app_methods_79_git.jsonl --summary results/eval/app_methods_79_git.summary.json

运行记录：

| 项目 | 记录 |
|---|---|
| 实际耗时 | 约 40 分钟（09:20–10:00，Asia/Shanghai） |
| 测试 | 53 项全部通过 |
| 评测 | 22 条与 79 个快照各重跑一次（version 作用域，7 方法） |
| 接口/CLI | CLI 两种作用域正常；版本视图 885 文件、3 个 Git 补齐文件告警正确 |
| 子进程 | 拉取、重建、评测进程均已退出，无遗留后台任务 |

## 9. 2026-11-18 更新：独立测试集与第一阶段收尾

本轮完成了冻结 45 条测试集在 Git 验证版本视图上的独立评测，并完成工程收尾。

| 项目 | 结果 |
|---|---|
| 测试集完整性 | 45 条，去重 45，与开发集/探索集重叠 0，全部有元数据与 Gold |
| 新增版本视图 | 37 个 Commit；加上此前 79 个共 116 个 Commit / 98,850 文件，内容一致率 1.0，完整率 1.0 |
| 独立评测 | 7 种方法 × 45 条，同一候选池；固定 RRF R@10 0.842，Protected 0.820 |
| Protected 结论 | 未优于 RRF：−2.22pp R@10（CI [−6.67pp, 0]），44 条同分、1 条下降、0 条提升；默认保持 RRF |
| 结构扩展 | 31 / 45 个测试快照有代码图；两段式覆盖较 R@10 提升 1.1pp（融合方法） |
| 测试与接口 | 53 项单测通过；CLI、/api/search、/api/compare、/api/repos、前端冒烟通过 |

关键产物：

- reports/stage1_final.md、reports/stage1_independent_eval.md
- results/eval/stage1_independent_methods.csv、stage1_independent_per_query.csv、stage1_independent_records.jsonl
- results/eval/test_split_audit.json、test_graph_build.json、version_integrity.csv（116 行）

已知限制：

1. 14 个较大的 sympy 快照在 90 秒构图时限内未完成，结构扩展在这些 Query 上不可用。
2. 11 个 Git 补齐文件没有 dense 向量（向量覆盖率 99.97%）。
3. 语料非 Python 文件不进入索引；浅克隆不能做祖先关系查询。
4. 独立测试仅 4 个仓库，Protected 差异来自 1 条 Query，不能称为显著。

运行记录：

| 项目 | 记录 |
|---|---|
| 实际耗时 | 约 70 分钟（12:32–13:42，Asia/Shanghai） |
| 评测 | 45 条 Query × 7 方法，两次（补图前后）；排名指标一致 |
| 构图 | 45 个测试快照：20 新建成功、11 复用、14 超过 90 秒时限 |
| 测试 | 53 项全部通过；API/CLI 冒烟通过 |
| 子进程 | 拉取、构图、评测与 uvicorn 均已退出，无遗留后台任务 |

下一阶段入口：

- 默认检索基线：固定 RRF（Top-10，扩展预算 10）。
- 如需补全结构扩展，可对剩余 14 个 sympy 快照增加构图时限或改用预算内构图，
  脚本为 scripts/build_test_graphs.py，输出 results/eval/test_graph_build.json。
- 第二阶段 Codex 修复闭环、反馈检索与 VS Code 插件尚未开发。

复现命令：

    /home/three/ir-work/venvs/swerank/bin/python scripts/prepare_snapshots.py --qids results/fusion/splits/test_queries.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/gitify_mirrors.py --repos matplotlib/matplotlib,pydata/xarray,pytest-dev/pytest,sympy/sympy --output /home/three/ir-work/gitmirror/fetch_report_test.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/verify_version_views.py --rebuild --output results/eval/version_integrity.csv --summary results/eval/version_integrity.summary.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py --qids results/fusion/splits/test_queries.json --scopes version --output results/eval/stage1_independent_records.jsonl --summary results/eval/stage1_independent_records.summary.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/analysis/independent_eval_report.py results/eval/stage1_independent_records.jsonl --methods-csv results/eval/stage1_independent_methods.csv --per-query-csv results/eval/stage1_independent_per_query.csv --summary results/eval/stage1_independent_summary.json
